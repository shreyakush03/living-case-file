"""A stand-in model that plays both cases' happy paths, for tests."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lcf.llm import Reply  # noqa: E402
from lcf.story_worker import main  # noqa: E402


def call(name, args):
    return Reply("", [{"id": None, "name": name, "args": args}], None, 1, 1)


def day(number):
    return f"2026-04-{number}"


def claims(prompt):
    name, text = re.search(r"--- (\S+) \(\w+\) ---\n(.*)\n\nList the dates", prompt, re.S).groups()
    text = text.split("\n\nLines that differ")[0]  # the document, not the old lines
    found = []
    if match := re.search(r"paid on\s+(\d+) March 2026", text):
        found.append({"subject": "payment_date", "value": f"2026-03-{match[1]}",
                      "quote": " ".join(text[text.index("states that"):].split()[:12])})
    if "court-notice" in name or "notice-copy" in name:
        if match := re.search(r"listed for (\d+) April 2026 at", text):
            found.append({"subject": "hearing_date", "value": day(match[1]),
                          "quote": f"listed for {match[1]} April 2026 at"})
        elif "is cancelled" in text:
            found.append({"subject": "hearing_date", "value": "cancelled", "cancels": True,
                          "quote": "for 20 April 2026 is cancelled"})
    for pattern in (r"by (10) April", r"on (14) April 2026, not"):
        if match := re.search(pattern, text):
            found.append({"subject": "bank_material_due", "value": day(match[1]),
                          "quote": " ".join(text[:match.end()].split()[-7:]),
                          "promised_by": "meera"})
    return found


def decisions(prompt):
    told = json.loads(prompt[:prompt.rindex("}") + 1])
    made = []
    for change in told["changes"]:
        now, source = change["now"], change["source"]
        if change["subject"] == "hearing_date" and change["kind"] == "cancels":
            made.append({"type": "cancel", "operation": "cancel_calendar_reminder",
                         "target": "hearing-reminder-01", "source": source, "reason": "cancelled"})
        elif change["subject"] == "hearing_date" and change["kind"] in ("new", "changes"):
            old = [p for p in told["open_proposals"]
                   if p["operation"] == "create_calendar_reminder"]
            made.append({"type": "modify" if old else "propose",
                         "operation": "create_calendar_reminder",
                         **({"target": str(old[0]["proposal_id"])} if old else {}),
                         "fields": {"remind_at": f"{day(int(now[-2:]) - 1)}T10:00:00+05:30"},
                         "source": source, "reason": "court date"})
        elif change["subject"] == "bank_material_due" and change["kind"] == "changes":
            made.append({"type": "modify", "operation": "update_task", "target": "T-BANK-01",
                         "fields": {"due": now}, "source": source, "reason": "moved"})
    return made


class Scripted:
    model = "scripted"

    def generate(self, system, messages, tools, **_):
        first, name = messages[0]["text"], tools[0]["name"]
        if name == "claims":
            return call("claims", {"claims": claims(first)})
        if name == "decide":
            return call("decide", {"decisions": decisions(first)})
        goal = first.split("Earlier work, for orientation")[0]
        done = [m["name"] for m in messages if m["role"] == "tool"]
        approval = re.search(r"Approval (\S+) is on record.*?operation (\w+), payload (\{.*?\})\. If",
                             goal, re.S)
        if approval and "apply_action" not in done:
            return call("apply_action", {"approval_id": approval[1], "operation": approval[2],
                                         "payload": json.loads(approval[3])})
        return call("submit_result", {"outcome": "success", "facts": {}, "evidence_ids": [],
                                      "answer": "Handled."})


if __name__ == "__main__":
    main(Path(sys.argv[1]), client=Scripted())
