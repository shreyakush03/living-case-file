"""Times one small tool call on each model, twice, to help choose one.

For models other than Gemini it also tries one long step that must answer through a tool, as the
research strategies do.

Usage: python check_model.py [MODEL ...]
"""
import sys
import time
from dataclasses import replace

from lcf.config import Settings
from lcf.llm import LLMError, make_client
from lcf.tools import CATALOGUE

GEMINI = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")

settings = Settings.from_env()
local = settings.provider == "ollama"
default = GEMINI if settings.provider == "gemini" else (settings.model,)
for model in sys.argv[1:] or default:
    try:
        client = make_client(replace(settings, model=model))
    except LLMError as error:
        sys.exit(str(error))
    for attempt in (1, 2):
        started = time.time()
        try:
            reply = client.generate(
                system="Use the tools to answer.",
                messages=[{"role": "user", "text": "Which documents are in this matter?"}],
                tools=[CATALOGUE["list_documents"], CATALOGUE["read_document"]],
                force_tool=None, timeout=600 if local else 60)
            used_tool = any(c["name"] == "list_documents" for c in reply.tool_calls)
            result = "chose the right tool" if used_tool else "did not use the tool"
        except LLMError as error:
            result = " ".join(str(error).split())[:110]
        print(f"{model:24} try {attempt}: {time.time() - started:5.1f}s  {result}", flush=True)
    if settings.provider == "gemini":
        continue
    filler = " ".join(f"Clause {n}. The supplier shall keep a record of delivery {n} and send it "
                      "to the buyer within ten days of the goods being received."
                      for n in range(1, 171))
    fact = "The buyer paid the invoice on 4 May."
    tool = {"name": "finding", "description": "Say when the invoice was paid, with the exact words.",
            "parameters": {"type": "object", "required": ["date", "quote"], "properties": {
                "date": {"type": "string"}, "quote": {"type": "string"}}}}
    started = time.time()
    try:
        reply = client.generate(
            system="Answer only from the document.", tools=[tool], force_tool="finding",
            messages=[{"role": "user", "text": f"{filler} {fact} {filler[:4000]}"}], timeout=1800)
        quoted = fact.rstrip(".") in str(reply.tool_calls[0]["args"].get("quote", ""))
        result = (f"{'quoted it exactly' if quoted else 'did NOT quote it exactly'} "
                  f"({reply.input_tokens} tokens read)")
    except LLMError as error:
        result = " ".join(str(error).split())[:110]
    print(f"{model:24} long step: {time.time() - started:5.1f}s  {result}", flush=True)
