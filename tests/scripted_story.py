"""A stand-in model that plays the story's happy path, for tests."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lcf.llm import Reply  # noqa: E402
from lcf.story_worker import main  # noqa: E402


def call(name, args):
    return Reply("", [{"id": None, "name": name, "args": args}], None, 1, 1)


class Scripted:
    model = "scripted"

    def generate(self, system, messages, tools, **_):
        goal = messages[0]["text"].split("Earlier work, for orientation")[0]
        done = [m["name"] for m in messages if m["role"] == "tool"]
        date = None
        if goal.startswith("Goal: No one has asked yet"):
            date = "19" if "court-notice v1" in goal else "22" if "court-notice v2" in goal else None
        elif "Which hearing details" in goal:
            date = "19"
        elif "Another court notice" in goal:
            date = "22"
        approval = re.search(r"Approval (\S+) is on record.*?operation (\w+), payload (\{.*?\})\. If",
                             goal, re.S)
        if approval and "apply_action" not in done:
            return call("apply_action", {"approval_id": approval[1], "operation": approval[2],
                                         "payload": json.loads(approval[3])})
        if date and "prepare_action" not in done:
            version = "v1" if date == "19" else "v2"
            return call("prepare_action", {
                "operation": "create_calendar_reminder",
                "payload": {"remind_at": f"2026-04-{date}T10:00:00+05:30"},
                "source_ids": [f"matter-a-court-notice:{version}"]})
        if goal.startswith("Goal: No one") and "write_artifact" not in done:
            return call("write_artifact", {"artifact_id": "research_note",
                                           "fields": {"text": "updated"}, "source_ids": []})
        return call("submit_result", {"outcome": "needs_approval" if date else "success",
                                      "facts": {}, "evidence_ids": [],
                                      "answer": "The reminder is handled."})


if __name__ == "__main__":
    main(Path(sys.argv[1]), client=Scripted())
