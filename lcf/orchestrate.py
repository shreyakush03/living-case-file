"""Task 1: named agents, and four ways of coordinating them.

single    one agent with every tool (the baseline in agent.py)
fixed     file reader, record keeper and researcher, one after another
parallel  the same three at once
adaptive  an orchestrator hands tasks to the agents, reads their reports and
          decides who works next, until it has enough

Every approach ends with a writer that answers and carries out approved actions.
Agents never talk to each other directly: reports pass through shared state.
LangChain runs the single agent, the orchestrator and the writer. CrewAI runs the
specialist agents. Permissions and approvals stay in tools.py for all of them.
Reports are saved, so a restarted worker does not repeat finished work.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from .agent import SYSTEM, run_agent
from .crew import run_specialist
from .harness import Harness
from .langchain_agent import ClientChatModel
from .llm import LLMError
from .store import Store
from .tools import CATALOGUE, Tools

SYSTEMS = ("single", "fixed", "parallel", "adaptive")

# Steps that change something never run beside another step.
WRITES = {"write_memory", "write_artifact", "prepare_action", "apply_action"}

FILE_TOOLS = ["list_documents", "search_documents", "read_document"]
NOTE_TOOLS = ["read_memory", "list_tasks", "read_artifacts"]
COURT_TOOLS = ["search_judgments", "read_judgment", "read_unit"]

# What each of the eight supplied analyses is useful for (from units/manifest.json).
UNIT_NOTES = {
    "metadata": "case name, court, date, parties",
    "document_type": "whether it is a judgment or an order",
    "ner": "people, organisations, courts, dates and provisions named in it",
    "citations": "other cases it refers to, to follow a line of authority",
    "rhetorical_roles": "which passages are facts, arguments, analysis or ruling",
    "extractive_summaries": "key passages copied from the judgment",
    "abstractive_summaries": "a rewritten summary with links to its claims",
    "conclusions": "the outcome and the passages supporting it",
}

MAX_STEPS = 8      # agent tasks in one request
MAX_ROUNDS = 5     # times the orchestrator may hand out work
FINAL_CALLS = 4    # model calls kept back to write the answer and act
FINAL_SECONDS = 30
STEP_CALLS = {"quick": 2, "thorough": 5}

# The team. Each agent has one job and only the tools for it.
AGENTS = {
    "document_analyst": {
        "job": "Reads this matter's documents, finds the current versions and points out "
               "contradictions.", "tools": FILE_TOOLS},
    "records_clerk": {
        "job": "Checks saved facts, tasks, approvals and work products, and updates notes "
               "when asked.", "tools": NOTE_TOOLS + ["read_document", "write_memory",
                                                     "write_artifact"]},
    "legal_researcher": {
        "job": "Searches the court library and opens the passages that matter.",
        "tools": COURT_TOOLS},
    "action_officer": {
        "job": "Prepares reminders, tasks and messages, and applies only what is approved.",
        "tools": ["list_tasks", "read_document", "prepare_action", "apply_action"]},
    "reviewer": {
        "job": "Checks another agent's findings against the sources and reports anything "
               "unsupported or missing.",
        "tools": ["list_documents", "read_document", "read_judgment"]},
}


def step(step_id: str, goal: str, tools: list[str], depends_on=(), depth="thorough",
         agent: str = "") -> dict:
    return {"id": step_id, "agent": agent or step_id, "goal": goal, "tools": tools,
            "depends_on": list(depends_on), "depth": depth}


FIXED = [
    step("document_analyst", "Find and read the current documents that bear on the goal.",
         FILE_TOOLS),
    step("records_clerk", "Compare saved facts, tasks and approvals with those documents.",
         NOTE_TOOLS + ["read_document"], ["document_analyst"]),
    step("legal_researcher", "If the goal needs legal authority, search the court library and "
         "open the passages. Otherwise report that no research is needed.", COURT_TOOLS,
         ["records_clerk"]),
]
PARALLEL = [
    step("document_analyst", "Find and read the current documents that bear on the goal.",
         FILE_TOOLS),
    step("records_clerk", "Report the saved facts, tasks and approvals that bear on the goal.",
         NOTE_TOOLS),
    step("legal_researcher", "If the goal needs legal authority, search the court library and "
         "open the passages. Otherwise report that no research is needed.", COURT_TOOLS),
]

TEXT = {"type": "string"}
LIST = {"type": "array", "items": TEXT}

DELEGATE = {
    "name": "delegate",
    "description": "Hand the next tasks to agents, or give none to finish.",
    "parameters": {"type": "object", "properties": {
        "assignments": {"type": "array", "description": "Tasks to run now. Those in one call "
                        "run at the same time. Empty when nothing more is needed.",
                        "items": {"type": "object", "properties": {
                            "agent": {**TEXT, "enum": list(AGENTS)},
                            "task": {**TEXT, "description": "What this agent must find out or do"},
                            "depth": {**TEXT, "enum": list(STEP_CALLS)},
                            "may_save": {"type": "boolean", "description": "True only if this "
                                         "task must change saved notes, work products or actions"},
                        }, "required": ["agent", "task"]}},
        "reason": {**TEXT, "description": "Why these agents now, or why the work is complete"},
        "question": {**TEXT, "description": "A question for the user, only if work cannot "
                                            "proceed without the answer"},
    }, "required": ["assignments", "reason"]},
}

REPORT_STEP = {
    "name": "report_step",
    "description": "Finish this step.",
    "parameters": {"type": "object", "properties": {
        "findings": {**TEXT, "description": "What you found, with document IDs. Say what is "
                                            "missing or uncertain."},
        "status": {**TEXT, "enum": ["done", "blocked"]},
    }, "required": ["findings", "status"]},
}

ORCHESTRATOR = """You lead a team of agents at a law firm. You do not do the work yourself.

- Hand out only the work that is needed now. You will see each report and can hand out more.
- Tasks given together run at the same time, so give together only tasks that do not need each other.
- For a simple lookup assign nothing: the writer can do it.
- Do not ask for notes, work products or actions unless the goal asks for them.
- Use the reviewer when a finding is doubtful or will be relied on.
- Give quick depth for a lookup and thorough for reading or research.
- Assign nothing once the reports answer the goal. A writer then answers and carries out approved actions.
- Ask a question only if no useful work can be done without the answer."""

WORKER = SYSTEM.replace("Always finish by calling submit_result.",
                        "Do only the step you are given, then call report_step.")


def check_assignments(raw: list, available: list[str], done: list[str]) -> list[dict]:
    """Keep the orchestrator inside the rules: known agents, their own tools, a step limit."""
    steps, names = [], list(done)
    for item in raw or []:
        if len(names) >= MAX_STEPS:
            break
        if not isinstance(item, dict) or item.get("agent") not in AGENTS:
            continue
        agent = item["agent"]
        times = sum(n == agent or n.startswith(f"{agent}_again") for n in names)
        step_id = agent if not times else f"{agent}_again{times}"
        names.append(step_id)
        tools = [t for t in AGENTS[agent]["tools"] if t in available
                 and (item.get("may_save") or t not in WRITES)]
        steps.append(step(
            step_id, str(item.get("task", "")), tools, done,
            item.get("depth") if item.get("depth") in STEP_CALLS else "thorough", agent))
    return steps


def next_wave(pending: list[dict], done: set[str]) -> list[dict]:
    """The steps that may start now. A step that writes starts alone."""
    ready = [s for s in pending if set(s["depends_on"]) <= done]
    readers = [s for s in ready if not WRITES & set(s["tools"])]
    return readers or ready[:1]


def _database(store: Store) -> str:
    return store.db.execute("PRAGMA database_list").fetchone()[2]


class Run:
    def __init__(self, store, tools, client, *, system, run_id, goal, max_model_calls, deadline,
                 on_step=None, system_prompt=SYSTEM, arrival=None, quick_client=None):
        self.quick_client = quick_client
        self.arrival = arrival  # information that turns up after the first steps
        self.system_prompt = system_prompt
        self.store, self.tools, self.client = store, tools, client
        self.system, self.run_id, self.goal = system, run_id, goal
        self.max_calls, self.deadline, self.on_step = max_model_calls, deadline, on_step
        self.key = f"plan:{run_id}"

    def say(self, text: str) -> None:
        if self.on_step:
            self.on_step(text)

    def delegate(self, state: dict, news: list[str]) -> dict:
        """One orchestrator turn: read the reports so far and hand out the next tasks."""
        available = [n for n in self.tools.names if n != "submit_result"]
        lines = [f"Goal: {self.goal}",
                 f"Documents: {self.tools._list_documents()['documents']}", "Your agents:"]
        lines += [f"- {name}: {about['job']}" for name, about in AGENTS.items()
                  if set(about["tools"]) & set(available)]
        if "read_unit" in available:
            lines.append("The legal researcher can open saved analyses with read_unit "
                         "(machine-made, may be wrong):")
            lines += [f"- {name}: {about}" for name, about in UNIT_NOTES.items()]
            lines.append("Name the analysis in the task if one helps, and say why in reason.")
        if state["done"]:
            lines.append("Reports so far:")
            lines += [f"- {k} ({v['status']}): {v['findings']}" for k, v in state["done"].items()]
        if news:
            lines.append(f"New information has arrived: {news}")
        self.say("The orchestrator is deciding who works next")
        model = ClientChatModel(client=self.client, store=self.store, max_calls=self.max_calls,
                                deadline=self.deadline, on_step=self.on_step)
        reply = model.bind_tools([DELEGATE], tool_choice="delegate").invoke(
            [SystemMessage(ORCHESTRATOR), HumanMessage("\n".join(lines))])
        args = next((c["args"] for c in reply.tool_calls if c["name"] == "delegate"), {})
        steps = check_assignments(args.get("assignments"), available, list(state["done"]))
        return {"steps": steps, "reason": args.get("reason", ""),
                "question": args.get("question", "")}

    def hand_out(self, state: dict) -> bool:
        """Ask the orchestrator for more work. False when there is none to give."""
        if (state["rounds"] >= MAX_ROUNDS or len(state["done"]) >= MAX_STEPS
                or self.max_calls - self.store.usage()["model_calls"] <= FINAL_CALLS + 1
                or time_left(self.deadline) <= FINAL_SECONDS):
            return False
        news = self.store.take_notifications()
        turn = self.delegate(state, news)
        first = state["rounds"] == 0
        state["rounds"] += 1
        state["plan"] = {"steps": state["plan"]["steps"] + turn["steps"],
                         "reason": turn["reason"], "question": turn["question"]}
        self.save(state)
        kind = "plan" if first else "replanned" if news else "delegated"
        self.store.log(kind, **turn, **({"because": news} if news else {}))
        return bool(turn["steps"])

    def work_step(self, item: dict, inputs: dict, quota: int, database: str) -> dict:
        """One specialist with its own conversation, its own tools and a call limit."""
        store = Store(Path(database))
        try:
            harness = self.tools.harness
            tools = Tools(store, self.tools.actor, available=self.tools.names,
                          max_calls=self.tools.max_calls, matter=self.tools.matter,
                          harness=Harness(harness.path, store) if harness else None,
                          library=self.tools.library)
            tools.names = [n for n in self.tools.names if n in item["tools"]]
            talk = f"{self.run_id}:{item['id']}"
            if store.messages(talk):  # a restart: the unfinished step runs again
                store.log("step_restarted", step=item["id"])
                talk += f":{len(store.messages(talk))}"
            text = f"Overall goal: {self.goal}\nYour step: {item['goal']}"
            if set(item["tools"]) - {"search_judgments", "read_judgment", "read_unit"}:
                text += f"\nDocuments you may open: {tools._list_documents()['documents']}"
            if inputs:
                text += f"\nResults of earlier steps: {inputs}"
            # Model configuration is chosen per step: quick lookups can use the lighter model.
            client = (item["depth"] == "quick" and self.quick_client) or self.client
            store.log("model_chosen", step=item["id"], depth=item["depth"], model=client.model)
            job = AGENTS[item["agent"]]["job"]
            return run_specialist(
                store, tools, client, name=item["agent"], instructions=f"{job}\n\n{WORKER}",
                task=text,
                talk=talk, report_schema=REPORT_STEP, quota=quota,
                max_calls=self.max_calls - FINAL_CALLS, deadline=self.deadline - FINAL_SECONDS)
        except LLMError as error:
            return {"status": "blocked", "findings": f"Stopped: {error}"}
        finally:
            store.close()

    def execute(self) -> dict:
        state = self.store.get_value(self.key)
        if state is None:
            self.store.log("started", run_id=self.run_id, goal=self.goal, system=self.system)
            self.store.set_value("private_context",
                                 bool(self.store.get_value("carried_private")))
            if self.system == "adaptive":
                state = {"plan": {"steps": [], "reason": "", "question": ""}, "done": {},
                         "rounds": 0, "postponed": []}
                self.hand_out(state)
            else:
                preset = FIXED if self.system == "fixed" else PARALLEL
                steps = [{**s, "tools": [t for t in s["tools"] if t in self.tools.names]}
                         for s in preset]
                plan = {"steps": [s for s in steps if s["tools"]], "reason": "preset order",
                        "question": ""}
                state = {"plan": plan, "done": {}, "rounds": 0, "postponed": []}
                self.store.log("plan", **plan)
            self.save(state)
        else:
            self.store.log("resumed", run_id=self.run_id)

        database = _database(self.store)
        while True:
            pending = [s for s in state["plan"]["steps"]
                       if s["id"] not in state["done"] and s["id"] not in state["postponed"]]
            wave = next_wave(pending, set(state["done"]))
            if not wave:
                if self.system == "adaptive" and not state["postponed"] and self.hand_out(state):
                    continue
                break
            spare = self.max_calls - FINAL_CALLS - self.store.usage()["model_calls"]
            if spare < len(wave):
                wave = wave[:max(spare, 0)]
            if not wave or time_left(self.deadline) <= FINAL_SECONDS:
                state["postponed"] += [s["id"] for s in pending]
                self.store.log("postponed", steps=state["postponed"],
                               reason="not enough model calls or time left")
                break
            share = max(1, spare // len(pending))
            self.store.log("wave", steps=[s["id"] for s in wave],
                           together=len(wave) > 1)
            self.say("Working on " + ", ".join(s["id"] for s in wave)
                     + (" at the same time" if len(wave) > 1 else ""))
            with ThreadPoolExecutor(max_workers=len(wave)) as pool:
                jobs = [pool.submit(
                    self.work_step, s,
                    {d: state["done"][d]["findings"] for d in s["depends_on"] if d in state["done"]},
                    min(share, STEP_CALLS[s["depth"]]), database) for s in wave]
                for item, job in zip(wave, jobs):
                    state["done"][item["id"]] = job.result()
                    self.store.log("step_finished", step=item["id"], agent=item["agent"],
                                   tools=item["tools"],
                                   **state["done"][item["id"]])
            self.save(state)
            if self.arrival:
                self.arrival(self.store)
                self.arrival = None
        return self.finish(state)

    def finish(self, state: dict) -> dict:
        notes = [f"Goal: {self.goal}",
                 "You are the writer. Reports from the agents (check anything doubtful):"]
        notes += [f"- {k} ({v['status']}): {v['findings']}" for k, v in state["done"].items()]
        if state["postponed"]:
            notes.append(f"Not done, say so: {', '.join(state['postponed'])}")
        if state["plan"]["question"]:
            notes.append(f"Ask the user this if it is still open: {state['plan']['question']}")
        self.say("Writing the answer")
        return run_agent(self.store, self.tools, self.client, run_id=f"{self.run_id}:final",
                         goal="\n".join(notes), max_model_calls=self.max_calls,
                         deadline=self.deadline, on_step=self.on_step, fresh=False,
                         system=self.system_prompt)

    def save(self, state: dict) -> None:
        self.store.set_value(self.key, state)


def time_left(deadline: float) -> float:
    return deadline - time.time()


def run_system(system: str, store, tools, client, *, run_id, goal, max_model_calls, deadline,
        on_step=None, system_prompt: str = SYSTEM, arrival=None, quick_client=None) -> dict:
    """Run one request with the chosen organisation."""
    if system not in SYSTEMS:
        raise ValueError(f"Unknown system {system}")
    spare = max_model_calls - store.usage()["model_calls"]
    if system != "single" and spare < FINAL_CALLS + 3 and not store.get_value(f"plan:{run_id}"):
        store.log("system_changed", wanted=system, used="single",
                  reason="too few model calls to plan")
        system = "single"
    arguments = dict(run_id=run_id, goal=goal, max_model_calls=max_model_calls,
                     deadline=deadline, on_step=on_step)
    if system == "single":
        return run_agent(store, tools, client, system=system_prompt, **arguments)
    try:
        return Run(store, tools, client, system=system, system_prompt=system_prompt,
                   arrival=arrival, quick_client=quick_client, **arguments).execute()
    except LLMError as error:
        result = {"outcome": "failed", "facts": {}, "evidence_ids": [],
                  "rejected_evidence_ids": [], "answer": f"The run stopped early: {error}"}
        store.set_value("result", result)
        store.log("stopped_early", run_id=run_id, reason=str(error))
        return result
