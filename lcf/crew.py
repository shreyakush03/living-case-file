"""Specialist agents, run as CrewAI agents.

Each plan step becomes a CrewAI Agent with its own tools and a Task, run by a
Crew. The model call goes through our client and the tools go through our
permission-checked layer, so CrewAI organises the work but cannot widen access.
Telemetry and trace upload are switched off because matter data is confidential.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any

os.environ["CREWAI_DISABLE_TELEMETRY"] = "true"
os.environ["OTEL_SDK_DISABLED"] = "true"
os.environ["CREWAI_TRACING_ENABLED"] = "false"

from crewai import Agent, Crew, Task
from crewai.llms.base_llm import BaseLLM
from crewai.tools import BaseTool
from pydantic import create_model

from .llm import LLMError, generate_with_retry

logging.getLogger("crewai.llms.base_llm").setLevel(logging.ERROR)


class CaseLLM(BaseLLM):
    """Our model client, presented to CrewAI."""

    case_client: Any = None
    case_store: Any = None
    talk: str = ""
    schemas: list = []
    max_calls: int = 0
    deadline: float = 0
    turns: int = 0
    quota: int = 1
    written: int = 0
    raw: dict = {}
    error: str = ""

    def supports_function_calling(self) -> bool:
        return True

    def call(self, messages, tools=None, callbacks=None, available_functions=None,
             from_task=None, from_agent=None, response_model=None):
        system, ours = [], []
        for message in [{"role": "user", "content": messages}] if isinstance(messages, str) else messages:
            role, content = message["role"], message.get("content") or ""
            if role == "system":
                system.append(content)
            elif role == "assistant":
                calls = [{"id": c["id"], "name": c["function"]["name"],
                          "args": json.loads(c["function"]["arguments"] or "{}")}
                         for c in message.get("tool_calls") or []]
                ours.append({"role": "assistant", "text": content if content != "None" else "",
                             "tool_calls": calls,
                             "raw": self.raw.get(calls[0]["id"]) if calls else None})
            elif role == "tool":
                try:
                    result = json.loads(content)
                except ValueError:
                    result = {"text": content}
                ours.append({"role": "tool", "id": message["tool_call_id"],
                             "name": message.get("name"), "result": result})
            else:
                ours.append({"role": "user", "text": content})
        self._save(ours)
        self.turns += 1
        try:
            reply = generate_with_retry(
                self.case_client, self.case_store, max_calls=self.max_calls,
                deadline=self.deadline, system="\n\n".join(system), messages=ours,
                tools=self.schemas, force_tool="report_step" if self.turns >= self.quota else None)
        except LLMError as error:
            self.error = str(error)
            raise
        calls = [{**c, "id": c["id"] or f"call_{self.turns}_{n}"}
                 for n, c in enumerate(reply.tool_calls)]
        self._save(ours + [{"role": "assistant", "text": reply.text, "tool_calls": calls,
                            "raw": reply.raw}])
        if not calls:
            return reply.text or "No findings."
        self.raw[calls[0]["id"]] = reply.raw
        return [{"id": c["id"], "type": "function",
                 "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                for c in calls]

    def _save(self, messages: list) -> None:
        """Keep the conversation, so a reviewer can see what reached the model."""
        for message in messages[self.written:]:
            self.case_store.add_message(self.talk, message)
        self.written = max(self.written, len(messages))


class CaseTool(BaseTool):
    handler: Any = None

    def _run(self, **arguments) -> str:
        return self.handler({k: v for k, v in arguments.items() if v is not None})


def crew_tool(schema: dict, handler, final: bool = False) -> CaseTool:
    fields = {name: (Any, None) for name in schema["parameters"]["properties"]}
    return CaseTool(name=schema["name"], description=schema["description"],
                    args_schema=create_model(f"{schema['name']}_arguments", **fields),
                    handler=handler, result_as_answer=final)


def run_specialist(store, tools, client, *, name: str, instructions: str, task: str, talk: str,
                   report_schema: dict, quota: int, max_calls: int, deadline: float) -> dict:
    """One CrewAI agent doing one step. Returns its status and findings."""
    report, lock = {}, threading.Lock()

    def use(tool_name):
        def handler(arguments):
            with lock:  # one at a time: the store is a single database connection
                return json.dumps(tools.call(tool_name, arguments), default=str)
        return handler

    def finish(arguments):
        report.update(status=arguments.get("status", "done"),
                      findings=arguments.get("findings", ""))
        return report["findings"] or "noted"

    llm = CaseLLM(model=client.model, case_client=client, case_store=store, talk=talk,
                  schemas=tools.schemas() + [report_schema], max_calls=max_calls,
                  deadline=deadline, quota=quota)
    offered = [crew_tool(s, use(s["name"])) for s in tools.schemas()]
    offered.append(crew_tool(report_schema, finish, final=True))
    agent = Agent(role=name.replace("_", " "), goal="Complete the step you are given.",
                  backstory=instructions, tools=offered, llm=llm, max_iter=quota + 1,
                  max_retry_limit=0, cache=False, allow_delegation=False, verbose=False)
    work = Task(description=task, agent=agent,
                expected_output="Findings with document IDs, given through report_step.")
    try:
        answer = Crew(agents=[agent], tasks=[work], verbose=False, tracing=False).kickoff()
    except Exception as error:  # CrewAI wraps model errors in its own types
        return {"status": "blocked", "findings": f"Stopped: {llm.error or error}"}
    if report:
        return report
    if llm.turns >= quota:
        return {"status": "blocked", "findings": "Stopped at its call limit."}
    return {"status": "done", "findings": answer.raw}
