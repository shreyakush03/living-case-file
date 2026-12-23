"""Times one small tool call on each model, twice, to help choose one.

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
                force_tool=None, timeout=60)
            used_tool = any(c["name"] == "list_documents" for c in reply.tool_calls)
            result = "chose the right tool" if used_tool else "did not use the tool"
        except LLMError as error:
            result = " ".join(str(error).split())[:110]
        print(f"{model:24} try {attempt}: {time.time() - started:5.1f}s  {result}", flush=True)
