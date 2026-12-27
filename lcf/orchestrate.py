"""Task 1: one agent, and six ways of organising several agents.

single         one agent with every tool (the baseline in agent.py)
sequential     a fixed line of agents, each building on the reports before it
parallel       independent agents at the same time, then one writer
router         one decision picks the kind of request, which sets the agents
evaluator      a drafter writes, a reviewer checks it against the sources, and the
               draft is revised until accepted (evaluator-optimizer)
hierarchical   a manager briefs team leads, who brief and sum up their own agents
orchestrator   an orchestrator hands out tasks, reads the reports and decides who
               works next, also when new information arrives (orchestrator-workers)
dynamic        a plan made for this one request, with no fixed roster (dynamic.py)

The first six share one executor and differ only in next_steps(). Every one ends with a
writer that answers and carries out approved actions. Agents never talk to each
other directly: reports pass through shared state, which is saved, so a restarted
worker does not repeat finished work.

LangGraph runs the flow between the agents. LangChain runs the single agent, the
deciding calls and the writer. CrewAI runs the agents in agents.py. Permissions
and approvals stay in tools.py for all.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .agent import SYSTEM, run_agent
from .agents import AGENTS, TEAMS, UNIT_NOTES, WRITES, narrowed, team_for
from .crew import run_specialist
from .harness import Harness
from .langchain_agent import ClientChatModel
from .llm import LLMError
from .memory import for_agent
from .store import Store
from .tools import Tools

PATTERNS = ("sequential", "parallel", "router", "evaluator", "hierarchical", "orchestrator")
SYSTEMS = ("single", *PATTERNS, "dynamic")
OLD_NAMES = {"fixed": "sequential", "adaptive": "orchestrator"}  # used by earlier results

MAX_STEPS = 8      # agent tasks in one request
MAX_ROUNDS = 5     # times the orchestrator may hand out work
MAX_REVISIONS = 2  # times the drafter may be sent back
FINAL_CALLS = 4    # model calls kept back to write the answer and act
FINAL_SECONDS = 30
STEP_CALLS = {"quick": 2, "thorough": 5, "deep": 8}


def step(step_id: str, goal: str, tools: list[str] | None = None, depends_on=(),
         depth="thorough", agent: str = "") -> dict:
    agent = agent or step_id
    if tools is None:  # read-only unless the caller says otherwise
        tools = [t for t in AGENTS[agent]["tools"] if t not in WRITES]
    return {"id": step_id, "agent": agent, "goal": goal, "tools": tools,
            "depends_on": list(depends_on), "depth": depth}


READ_FILE = "Find and read the current documents that bear on the goal. Set out each side's account."
READ_RECORDS = "Report the saved facts, tasks and approvals that bear on the goal."
RESEARCH = ("If the goal needs legal authority, search the court library and open the passages. "
            "Otherwise report that no research is needed.")
ASK_CLIENT = "List what is still missing from the client's side and word a question for each item."
CHECK = "Check the findings that the answer will rely on against their sources."

SEQUENTIAL = [
    step("document_analyst", READ_FILE),
    step("records_clerk", READ_RECORDS, None, ["document_analyst"], "quick"),
    step("legal_researcher", RESEARCH, None, ["document_analyst", "records_clerk"]),
    step("reviewer", CHECK, None, ["document_analyst", "records_clerk", "legal_researcher"]),
]
PARALLEL = [
    step("document_analyst", READ_FILE),
    step("records_clerk", READ_RECORDS, None, (), "quick"),
    step("legal_researcher", RESEARCH),
    step("client_coordinator", ASK_CLIENT, None, (), "quick"),
]
ROUTES = {
    "lookup": ("One fact or a short answer from the file. The writer can do it alone.", []),
    "matter_review": ("A brief or preparation of the whole matter.", [
        step("document_analyst", READ_FILE),
        step("client_coordinator", ASK_CLIENT, None, (), "quick"),
        step("legal_researcher", RESEARCH, None, ["document_analyst"]),
        step("reviewer", CHECK, None, ["document_analyst", "legal_researcher"])]),
    "legal_research": ("A question of law or whether an authority supports a point.", [
        step("legal_researcher", RESEARCH),
        step("reviewer", CHECK, None, ["legal_researcher"])]),
    "client_update": ("Something to ask or tell the client.", [
        step("client_coordinator", ASK_CLIENT)]),
    "pending_work": ("Reminders, tasks, messages, approvals, or checking what was saved.", [
        step("records_clerk", READ_RECORDS),
        step("document_analyst", READ_FILE)]),
    "file_update": ("New or corrected documents, dates or facts.", [
        step("document_analyst", READ_FILE),
        step("records_clerk", READ_RECORDS)]),
}

TEXT = {"type": "string"}


def delegate_schema(names, what: str = "agent") -> dict:
    return {
        "name": "delegate",
        "description": f"Hand the next tasks to {what}s, or give none to finish.",
        "parameters": {"type": "object", "properties": {
            "assignments": {"type": "array", "description": "Tasks to run now. Those in one call "
                            "run at the same time. Empty when nothing more is needed.",
                            "items": {"type": "object", "properties": {
                                "agent": {**TEXT, "enum": list(names)},
                                "task": {**TEXT, "description": f"What this {what} must find out "
                                                                "or do"},
                                "depth": {**TEXT, "enum": ["quick", "thorough"]},
                                "may_save": {"type": "boolean", "description": "True only if this "
                                             "task must change saved notes, work products or "
                                             "actions"},
                            }, "required": ["agent", "task"]}},
            "reason": {**TEXT, "description": "Why these now, or why the work is complete"},
            "question": {**TEXT, "description": "A question for the user, only if work cannot "
                                                "proceed without the answer"},
        }, "required": ["assignments", "reason"]},
    }


CHOOSE_ROUTE = {
    "name": "choose_route", "description": "Say what kind of request this is.",
    "parameters": {"type": "object", "properties": {
        "route": {**TEXT, "enum": list(ROUTES)}, "reason": TEXT}, "required": ["route", "reason"]},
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

VERDICT = {
    **REPORT_STEP, "description": "Give your verdict on the draft.",
    "parameters": {"type": "object", "properties": {
        **REPORT_STEP["parameters"]["properties"],
        "findings": {**TEXT, "description": "What must change, each with its source, or why the "
                                            "draft can be accepted."},
        "verdict": {**TEXT, "enum": ["accept", "revise"]},
    }, "required": ["findings", "status", "verdict"]},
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
MANAGER = """You manage a law firm's teams. Give each team that is needed one clear objective.
Leave out teams the goal does not need. For a simple lookup assign no team."""
LEAD = """You lead one team at a law firm. Turn your objective into tasks for your own agents.
Use only the agents you need. They work at the same time, so do not make one task wait for another."""
LEAD_SUMMARY = """You lead one team at a law firm. Sum up your agents' reports for the manager.
Keep every document ID, uncertainty and disagreement. Add nothing that is not in the reports."""
ROUTER = """You sort requests for a law firm assistant. Choose the one route that fits best."""

WORKER = SYSTEM.replace("Always finish by calling submit_result.",
                        "Do only the step you are given, then call report_step.")


def check_assignments(raw: list, team: dict[str, dict], done: list[str],
                      depends_on: list[str] | None = None) -> list[dict]:
    """Keep a leader inside the rules: known agents, their own tools, a step limit."""
    steps, names = [], list(done)
    for item in raw or []:
        if len(names) >= MAX_STEPS:
            break
        if not isinstance(item, dict) or item.get("agent") not in team:
            continue
        agent = item["agent"]
        step_id = numbered(agent, names)
        names.append(step_id)
        tools = [t for t in team[agent]["tools"] if item.get("may_save") or t not in WRITES]
        steps.append(step(
            step_id, str(item.get("task", "")), tools,
            done if depends_on is None else depends_on,
            item.get("depth") if item.get("depth") in ("quick", "thorough") else "thorough",
            agent))
    return steps


def numbered(agent: str, names: list[str]) -> str:
    times = sum(n == agent or n.startswith(f"{agent}_again") for n in names)
    return agent if not times else f"{agent}_again{times}"


def next_wave(pending: list[dict], done: set[str]) -> list[dict]:
    """The steps that may start now. A step that writes starts alone."""
    ready = [s for s in pending if set(s["depends_on"]) <= done]
    readers = [s for s in ready if not WRITES & set(s["tools"])]
    return readers or ready[:1]


def _database(store: Store) -> str:
    return store.db.execute("PRAGMA database_list").fetchone()[2]


def gathered(old: list, new: list | None) -> list:
    """LangGraph adds the agents' reports together. None starts a new wave."""
    return [] if new is None else old + new


class Flow(TypedDict):
    wave: list
    reports: Annotated[list, gathered]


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
        self.team = team_for(tools.actor, tools.names)

    def say(self, text: str) -> None:
        if self.on_step:
            self.on_step(text)

    # --- deciding calls ------------------------------------------------------
    def decide(self, instructions: str, lines: list[str], schema: dict, quick=False) -> dict:
        """One model call that must answer through the given schema."""
        client = (quick and self.quick_client) or self.client
        model = ClientChatModel(client=client, store=self.store, max_calls=self.max_calls,
                                deadline=self.deadline, on_step=self.on_step)
        reply = model.bind_tools([schema], tool_choice=schema["name"]).invoke(
            [SystemMessage(instructions), HumanMessage("\n".join(lines))])
        return next((c["args"] for c in reply.tool_calls if c["name"] == schema["name"]), {})

    def situation(self) -> list[str]:
        return [f"Goal: {self.goal}",
                f"Documents: {self.tools._list_documents()['documents']}"]

    def can_afford(self, calls: int = 1) -> bool:
        return (self.max_calls - self.store.usage()["model_calls"] >= FINAL_CALLS + 1 + calls
                and time_left(self.deadline) > FINAL_SECONDS)

    def fit(self, preset: list[dict]) -> list[dict]:
        """A preset line-up without the agents and tools this person or case does not have."""
        steps = []
        for item in preset:
            tools = [t for t in item["tools"] if t in self.team.get(item["agent"], {}).get("tools", [])]
            if tools:
                steps.append({**item, "tools": tools})
        names = {s["id"] for s in steps}
        return [{**s, "depends_on": [d for d in s["depends_on"] if d in names]} for s in steps]

    # --- the six patterns ------------------------------------------------------
    def next_steps(self, state: dict) -> dict | None:
        """More work for the agents, or None when it is time to write the answer."""
        first = state["rounds"] == 0
        if self.system in ("sequential", "parallel"):
            if not first:
                return None
            why = ("each agent needs the reports before it" if self.system == "sequential"
                   else "these agents do not need each other's results")
            return {"steps": self.fit(SEQUENTIAL if self.system == "sequential" else PARALLEL),
                    "reason": f"Fixed line-up: {why}."}
        return getattr(self, f"_{self.system}")(state, first)

    def _router(self, state: dict, first: bool) -> dict | None:
        if not first:
            return None
        self.say("Deciding what kind of request this is")
        choice = self.decide(ROUTER, self.situation() + [
            f"- {name}: {about}" for name, (about, _) in ROUTES.items()], CHOOSE_ROUTE, quick=True)
        route = choice.get("route") if choice.get("route") in ROUTES else "lookup"
        return {"steps": self.fit(ROUTES[route][1]), "route": route,
                "reason": f"Route {route}: {choice.get('reason', '')}"}

    def _evaluator(self, state: dict, first: bool) -> dict | None:
        done = state["done"]
        if first:
            return {"steps": self.fit([step(
                        "drafter", "Draft the complete answer to the goal, with the document ID "
                        "behind each point.", None, (), "deep")]),
                    "reason": "A drafter works first, so the reviewer has something to check."}
        if not done:
            return None
        last = list(done)[-1]
        drafts = [n for n in done if n.startswith("drafter")]
        if done[last]["status"] == "blocked":
            return None
        if last.startswith("drafter"):
            tools = [t for t in self.team.get("reviewer", {}).get("tools", []) if t not in WRITES]
            return {"steps": [step(numbered("reviewer", list(done)),
                                   "Evaluate the latest draft: is every point supported by its "
                                   "source, are both sides covered, is anything missing or "
                                   "overstated?", tools, [last], agent="reviewer")],
                    "reason": "The reviewer checks the draft against the sources."}
        if done[last].get("verdict") != "revise" or len(drafts) > MAX_REVISIONS:
            return None
        return {"steps": [step(numbered("drafter", list(done)),
                               "Revise the draft to deal with every comment. Keep what was "
                               "accepted.", self.fit([step("drafter", "")])[0]["tools"],
                               [drafts[-1], last], agent="drafter")],
                "reason": "The reviewer asked for changes."}

    def _hierarchical(self, state: dict, first: bool) -> dict | None:
        if first:
            teams = {name: [m for m in about["members"] if m in self.team]
                     for name, about in TEAMS.items()}
            teams = {name: members for name, members in teams.items() if members}
            self.say("The manager is briefing the team leads")
            orders = self.decide(MANAGER, self.situation() + ["Teams:"] + [
                f"- {name}: {TEAMS[name]['job']}" for name in teams],
                delegate_schema(teams, "team"))
            steps, state["teams"] = [], {}
            for order in orders.get("assignments") or []:
                name = order.get("agent") if isinstance(order, dict) else None
                if name not in teams or name in state["teams"] or not self.can_afford(2):
                    continue
                self.say(f"The {name.replace('_', ' ')} lead is handing out tasks")
                mine = self.decide(LEAD, self.situation() + [
                    f"Your objective: {order.get('task', '')}", "Your agents:"] + [
                    f"- {m}: {self.team[m]['job']}" for m in teams[name]],
                    delegate_schema(teams[name]))
                given = check_assignments(mine.get("assignments"),
                                          {m: self.team[m] for m in teams[name]},
                                          [s["id"] for s in steps], [])
                state["teams"][name] = [s["id"] for s in given]
                steps += [{**s, "team": name} for s in given]
            return {"steps": steps, "reason": orders.get("reason", ""),
                    "question": orders.get("question", "")}
        if not state.get("summed_up"):
            state["summed_up"] = True
            for name, members in state.get("teams", {}).items():
                reports = [f"- {m} ({state['done'][m]['status']}): {state['done'][m]['findings']}"
                           for m in members if m in state["done"]]
                if len(reports) < 2 or not self.can_afford():
                    continue  # one report needs no summing up
                self.say(f"The {name.replace('_', ' ')} lead is summing up")
                summary = self.decide(LEAD_SUMMARY, [f"Goal: {self.goal}", *reports], REPORT_STEP)
                if summary.get("findings"):
                    state.setdefault("summaries", {})[name] = summary["findings"]
                    self.store.log("team_summary", team=name, members=members,
                                   findings=summary["findings"])
        return None

    def _orchestrator(self, state: dict, first: bool) -> dict | None:
        if state["rounds"] >= MAX_ROUNDS or len(state["done"]) >= MAX_STEPS:
            return None
        news = self.store.take_notifications()
        lines = self.situation() + ["Your agents:"]
        lines += [f"- {name}: {about['job']}" for name, about in self.team.items()
                  if name != "drafter"]
        if "read_unit" in self.tools.names:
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
        team = {n: a for n, a in self.team.items() if n != "drafter"}
        turn = self.decide(ORCHESTRATOR, lines, delegate_schema(team))
        return {"steps": check_assignments(turn.get("assignments"), team, list(state["done"])),
                "reason": turn.get("reason", ""), "question": turn.get("question", ""),
                **({"because": news} if news else {})}

    def hand_out(self, state: dict) -> bool:
        """Get the next steps from the pattern. False when there are none."""
        if state["rounds"] and not self.can_afford():
            return False
        turn = self.next_steps(state)
        if turn is None:
            self.save(state)
            return False
        turn = {"question": "", **turn}
        kind = "plan" if not state["rounds"] else "replanned" if turn.get("because") else "delegated"
        state["rounds"] += 1
        state["plan"] = {"steps": state["plan"]["steps"] + turn["steps"],
                         "reason": turn["reason"], "question": turn["question"]}
        self.save(state)
        self.store.log(kind, pattern=self.system, **turn)
        return bool(turn["steps"])

    def work_step(self, item: dict, inputs: dict, quota: int, database: str) -> dict:
        """One specialist with its own conversation, its own tools and a call limit."""
        store = Store(Path(database))
        try:
            harness = self.tools.harness
            actor = narrowed(self.tools.actor, item["agent"])
            tools = Tools(store, actor, available=self.tools.names,
                          max_calls=self.tools.max_calls, matter=self.tools.matter,
                          harness=Harness(harness.path, store) if harness else None,
                          library=self.tools.library)
            tools.names = [n for n in self.tools.names if n in item["tools"]]
            tools.agent = item["agent"]
            talk = f"{self.run_id}:{item['id']}"
            if store.messages(talk):  # a restart: the unfinished step runs again
                store.log("step_restarted", step=item["id"])
                talk += f":{len(store.messages(talk))}"
            goal = self.goal
            if actor != self.tools.actor:
                # Lower clearance: leave out other agents' reports and the matter's memory.
                goal, inputs = goal.split("\n\nEarlier work, for orientation")[0], {}
            text = f"Overall goal: {goal}\nYour step: {item['goal']}"
            if "read_unit" in item["tools"]:
                text += ("\nSaved analyses you can open with read_unit (machine-made, may be "
                         "wrong). Use one only if it saves reading, and say which and why: "
                         + "; ".join(f"{n}: {about}" for n, about in UNIT_NOTES.items()
                                     if n in item.get("units", UNIT_NOTES)))
            if "read_document" in item["tools"]:
                text += f"\nDocuments you may open: {tools._list_documents()['documents']}"
            text += for_agent(store, item["agent"])
            if inputs:
                text += f"\nResults of earlier steps: {inputs}"
            # Model configuration is chosen per step: quick lookups can use the lighter model.
            client = (item["depth"] == "quick" and self.quick_client) or self.client
            store.log("model_chosen", step=item["id"], depth=item["depth"], model=client.model)
            report = run_specialist(
                store, tools, client, name=item["agent"],
                instructions=f"{self.job(item)}\n\n{WORKER}",
                task=text + self.extra(item), talk=talk, quota=quota,
                report_schema=self.report_form(item),
                max_calls=self.max_calls - FINAL_CALLS, deadline=self.deadline - FINAL_SECONDS)
            return self.checked(report, item, tools)
        except LLMError as error:
            return {"status": "blocked", "findings": f"Stopped: {error}"}
        finally:
            store.close()

    # What a way of working may change about one step (dynamic.py does).
    def job(self, item: dict) -> str:
        return AGENTS[item["agent"]]["job"]

    def extra(self, item: dict) -> str:
        """More for this step to read."""
        return ""

    def report_form(self, item: dict) -> dict:
        return VERDICT if self.system == "evaluator" and item["agent"] == "reviewer" else REPORT_STEP

    def checked(self, report: dict, item: dict, tools) -> dict:
        """The report as it is kept."""
        return report

    def before_wave(self, state: dict) -> None:
        """Called each time before the next steps are chosen."""

    def execute(self) -> dict:
        state = self.store.get_value(self.key)
        if state is None:
            self.store.log("started", run_id=self.run_id, goal=self.goal, system=self.system)
            self.store.set_value("private_context",
                                 bool(self.store.get_value("carried_private")))
            state = {"plan": {"steps": [], "reason": "", "question": ""}, "done": {},
                     "rounds": 0, "postponed": []}
            self.hand_out(state)
        else:
            self.store.log("resumed", run_id=self.run_id)

        graph = self.graph(state, _database(self.store))
        graph.invoke({"wave": []}, {"recursion_limit": 100})
        return self.finish(state)

    def graph(self, state: dict, database: str):
        """The run as a LangGraph graph: schedule, then agents side by side, then collect.

        The saved state stays in our own database, so a restarted worker does not repeat
        finished steps. The graph's state holds only the current wave and its reports.
        """
        def schedule(_: Flow) -> dict:
            """Choose the steps that start now, asking the pattern for more when none are left."""
            while True:
                self.before_wave(state)
                pending = [s for s in state["plan"]["steps"]
                           if s["id"] not in state["done"] and s["id"] not in state["postponed"]]
                wave = next_wave(pending, set(state["done"]))
                if wave:
                    break
                if state["postponed"] or not self.hand_out(state):
                    return {"wave": [], "reports": None}
            spare = self.max_calls - FINAL_CALLS - self.store.usage()["model_calls"]
            if spare < len(wave):
                wave = wave[:max(spare, 0)]
            if not wave or time_left(self.deadline) <= FINAL_SECONDS:
                state["postponed"] += [s["id"] for s in pending]
                self.store.log("postponed", steps=state["postponed"],
                               reason="not enough model calls or time left")
                return {"wave": [], "reports": None}
            share = max(1, spare // len(pending))
            self.store.log("wave", steps=[s["id"] for s in wave], together=len(wave) > 1)
            self.say(f"Working on {len(wave)} tasks side by side" if len(wave) > 1
                     else f"Working on: {wave[0].get('title') or wave[0]['id']}")
            return {"reports": None, "wave": [
                {"step": s, "quota": min(share, STEP_CALLS[s["depth"]]),
                 "inputs": {d: state["done"][d]["findings"]
                            for d in s["depends_on"] if d in state["done"]}} for s in wave]}

        def send_out(flow: Flow):
            """One Send per step: LangGraph runs them at the same time."""
            return [Send("agent", job) for job in flow["wave"]] or END

        def agent(job: dict) -> dict:
            item = job["step"]
            return {"reports": [(item["id"], self.work_step(item, job["inputs"], job["quota"],
                                                            database))]}

        def collect(flow: Flow) -> dict:
            reports = dict(flow["reports"])
            for job in flow["wave"]:  # the order handed out, not the order finished
                item = job["step"]
                state["done"][item["id"]] = {**reports[item["id"]], "agent": item["agent"]}
                self.store.log("step_finished", step=item["id"], tools=item["tools"],
                               **state["done"][item["id"]])
            self.save(state)
            if self.arrival:
                self.arrival(self.store)
                self.arrival = None
            return {}

        builder = StateGraph(Flow)
        builder.add_node("schedule", schedule)
        builder.add_node("agent", agent)
        builder.add_node("collect", collect)
        builder.add_edge(START, "schedule")
        builder.add_conditional_edges("schedule", send_out, ["agent", END])
        builder.add_edge("agent", "collect")
        builder.add_edge("collect", "schedule")
        return builder.compile()

    def finish(self, state: dict) -> dict:
        notes = [f"Goal: {self.goal}",
                 "You are the writer. Reports from the agents (check anything doubtful):"]
        summaries = state.get("summaries", {})
        covered = {m for name in summaries for m in state["teams"][name]}
        reports = {k: v for k, v in state["done"].items() if k not in covered}
        if self.system == "evaluator":  # only the last draft and the last verdict matter
            latest = {v["agent"]: k for k, v in reports.items()}
            reports = {k: v for k, v in reports.items() if k in latest.values()}
        notes += [f"- {k} ({v['status']}): {v['findings']}" for k, v in reports.items()]
        notes += [f"- {name} lead: {text}" for name, text in summaries.items()]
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


def save_brief(tools, result: dict, events: list[dict]) -> dict:
    """Keep the brief and its plan as a work product that later requests can build on."""
    plan = [f"{s['id']}: {s['goal']}" for e in events
            if e["type"] in ("plan", "delegated", "replanned") for s in e["steps"]]
    return tools._write_artifact("preliminary_brief", {"text": result["answer"], "items": plan},
                                 result["evidence_ids"])


def time_left(deadline: float) -> float:
    return deadline - time.time()


def run_system(system: str, store, tools, client, *, run_id, goal, max_model_calls, deadline,
        on_step=None, system_prompt: str = SYSTEM, arrival=None, quick_client=None) -> dict:
    """Run one request with the chosen organisation."""
    system = OLD_NAMES.get(system, system)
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
    kind = Run
    if system == "dynamic":
        from .dynamic import DynamicRun as kind  # it builds on this module
    try:
        return kind(store, tools, client, system=system, system_prompt=system_prompt,
                   arrival=arrival, quick_client=quick_client, **arguments).execute()
    except LLMError as error:
        result = {"outcome": "failed", "facts": {}, "evidence_ids": [],
                  "rejected_evidence_ids": [], "answer": f"The run stopped early: {error}"}
        store.set_value("result", result)
        store.log("stopped_early", run_id=run_id, reason=str(error))
        return result
