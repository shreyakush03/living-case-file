"""The agent loop, run by LangChain's create_agent.

LangChain decides when to call the model and when to run tools. The model call
still goes through our client, so pacing, call limits, token counts and the trace
stay in one place, and the tools still check every permission. Messages are saved
after each step, so a restarted worker carries on where it stopped.
"""
from __future__ import annotations

import os
import threading
import uuid
from typing import Any

# Matter data must not be traced to an outside service.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from .llm import generate_with_retry


def to_ours(message) -> dict:
    if isinstance(message, AIMessage):
        return {"role": "assistant", "text": message.text if isinstance(message.text, str)
                else message.text(), "raw": message.additional_kwargs.get("raw"),
                "tool_calls": [{"id": c["id"], "name": c["name"], "args": c["args"]}
                               for c in message.tool_calls]}
    if isinstance(message, ToolMessage):
        return {"role": "tool", "id": message.tool_call_id, "name": message.name,
                "result": message.artifact}
    return {"role": "user", "text": message.content}


def to_langchain(message: dict):
    if message["role"] == "assistant":
        return AIMessage(content=message.get("text") or "",
                         additional_kwargs={"raw": message.get("raw")},
                         tool_calls=[{"id": c["id"] or uuid.uuid4().hex, "name": c["name"],
                                      "args": c["args"]} for c in message["tool_calls"]])
    if message["role"] == "tool":
        return ToolMessage(content=str(message["result"]), name=message["name"],
                           tool_call_id=message["id"] or "", artifact=message["result"])
    return HumanMessage(content=message["text"])


class ClientChatModel(BaseChatModel):
    """Our model client, presented to LangChain as a chat model."""

    client: Any
    store: Any
    max_calls: int
    deadline: float
    on_step: Any = None

    @property
    def _llm_type(self) -> str:
        return "lcf-client"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        schemas = [convert_to_openai_tool(t)["function"] for t in tools]
        return self.bind(tools=schemas, tool_choice=tool_choice)

    def _generate(self, messages, stop=None, run_manager=None, tools=None, tool_choice=None,
                  **kwargs) -> ChatResult:
        system = "\n\n".join(m.content for m in messages if isinstance(m, SystemMessage))
        reply = generate_with_retry(
            self.client, self.store, max_calls=self.max_calls, deadline=self.deadline,
            on_step=self.on_step, system=system,
            messages=[to_ours(m) for m in messages if not isinstance(m, SystemMessage)],
            tools=tools or [], force_tool=tool_choice if isinstance(tool_choice, str) else None)
        answer = to_langchain({"role": "assistant", "text": reply.text, "raw": reply.raw,
                               "tool_calls": reply.tool_calls})
        return ChatResult(generations=[ChatGeneration(message=answer)])


def langchain_tools(tools) -> list[StructuredTool]:
    """Each LangChain tool calls the permission-checked tool layer."""
    def wrap(schema: dict) -> StructuredTool:
        name = schema["name"]

        def run(**arguments):
            result = tools.call(name, arguments)
            return str(result), result

        return StructuredTool(name=name, description=schema["description"],
                              args_schema=schema["parameters"], func=run,
                              response_format="content_and_artifact")

    return [wrap(s) for s in tools.schemas()]


class CaseFile(AgentMiddleware):
    """What our loop adds to LangChain's: saved messages, notices and a forced finish."""

    def __init__(self, store, tools, run_id, max_calls, on_step, saved: int):
        self.case_store, self.case_tools, self.run_id = store, tools, run_id
        self.max_calls, self.on_step, self.saved = max_calls, on_step, saved
        self.lock = threading.Lock()

    def save(self, messages) -> None:
        for message in messages[self.saved:]:
            self.case_store.add_message(self.run_id, to_ours(message))
        self.saved = max(self.saved, len(messages))

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime):
        self.save(state["messages"])
        if self.case_store.get_value("result"):
            return {"jump_to": "end"}
        notes = [f"Notification: {n}" for n in self.case_store.take_notifications()]
        last = state["messages"][-1]
        if not notes and isinstance(last, AIMessage) and not last.tool_calls:
            notes = ["Continue, or call submit_result to finish."]
        if notes:
            return {"messages": [HumanMessage(content=n) for n in notes]}
        return None

    def wrap_model_call(self, request, handler):
        self.save(request.state["messages"])
        left = self.max_calls - self.case_store.usage()["model_calls"]
        self.case_tools.last_chance = left <= 1
        if self.on_step:
            self.on_step("Waiting for the model")
        if left <= 1:
            request = request.override(tool_choice="submit_result")
        return handler(request)

    @hook_config(can_jump_to=["model"])
    def after_model(self, state, runtime):
        self.save(state["messages"])  # saved before any tool runs
        if not state["messages"][-1].tool_calls:
            return {"jump_to": "model"}
        return None

    def wrap_tool_call(self, request, handler):
        with self.lock:  # one tool at a time: the store is a single database connection
            if self.on_step:
                self.on_step(f"Using {request.tool_call['name']}")
            return handler(request)

    def after_agent(self, state, runtime):
        self.save(state["messages"])


def run_loop(store, tools, client, *, run_id: str, max_model_calls: int, deadline: float,
             on_step, system: str) -> None:
    """Run one agent until a result is stored. Model errors are raised to the caller."""
    saved = store.messages(run_id)
    case_file = CaseFile(store, tools, run_id, max_model_calls, on_step, saved=len(saved))
    model = ClientChatModel(client=client, store=store, max_calls=max_model_calls,
                            deadline=deadline, on_step=on_step)
    agent = create_agent(model, langchain_tools(tools), system_prompt=system,
                         middleware=[case_file])
    # The model call limit ends the run, so LangGraph's own step limit is set out of the way.
    agent.invoke({"messages": [to_langchain(m) for m in saved]},
                 config={"recursion_limit": 10 * max_model_calls + 20})
