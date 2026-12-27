"""Scores a finished Task 4 run against a checked list the agent never sees.

An action is a proposal, change, cancellation or question. A needed item counts once;
a second action for it, or one nobody needed, is unnecessary.
"""
from __future__ import annotations

import json
from pathlib import Path

CASES = Path(__file__).resolve().parent / "cases"


def _hit(item: dict, made: dict) -> bool:
    return made.get("type") in item["types"] and item["contains"].lower() in json.dumps(made).lower()


def score(report: dict, case: str) -> dict:
    expected = json.loads((CASES / case / "expected.json").read_text(encoding="utf-8"))
    by_window = {r["at"].removeprefix("window-"): r for r in report["reviews"]
                 if r["at"].startswith("window-")}
    windows = {i["window"] for i in expected["needed"]} | set(by_window)
    actions = [(w, d) for w, r in by_window.items() for d in r.get("decisions", [])]
    later = [d for r in report["reviews"] if not r["at"].startswith("window-")
             for d in r.get("decisions", [])]
    later += [{"type": "cancel" if str(p.get("operation")).startswith("cancel") else "propose", **p}
              for t in report["turns"] for p in t["new_proposals"]]
    later += [{"type": "ask", "question": t["answer"]} for t in report["turns"]
              if t["outcome"] in ("needs_approval", "abstained")]
    used, found, timing = set(), 0, {}
    for item in expected["needed"]:
        review = by_window.get(item["window"], {})
        if item["kind"] == "change":
            in_window = any(item["contains"] in str(c["after"]["value"])
                            for c in review.get("changes", []) if c["kind"] != "disputes")
            after = any(item["contains"] in str(c["after"]["value"])
                        for r in report["reviews"] for c in r.get("changes", []))
        else:
            match = next((n for n, (w, d) in enumerate(actions)
                          if n not in used and w == item["window"] and _hit(item, d)), None)
            in_window = match is not None
            if in_window:
                used.add(match)
            after = any(_hit(item, d) for d in later)
        found += in_window
        timing[item["id"]] = "in window" if in_window else "later" if after else "never"
    wanted = [(a["window"], area) for a in expected["affected"] for area in [tuple(a["areas"])]]
    flagged = sum(any(i["kind"] in areas for i in by_window.get(w, {}).get("affected", []))
                  for w, areas in wanted)
    needed_actions = sum(i["kind"] == "action" for i in expected["needed"])
    now = report["snapshots"][-1]["records"] if report["snapshots"] else {}
    first = report["initial"]
    kept = sum(first.get(a, {}).get(k) == now.get(a, {}).get(k)
               for a, k in (name.split(":") for name in expected["unrelated"]))
    total = len(expected["needed"])
    return {
        "windows": len(windows), "needed": total, "found_in_window": found,
        "recall_in_window": round(found / total, 2),
        "found_by_end": sum(v != "never" for v in timing.values()),
        "missed_changes": sum(v == "never" for v in timing.values()),
        "actions_in_windows": len(actions), "useful_actions": len(used),
        "precision": round(len(used) / len(actions), 2) if actions else None,
        "unnecessary": len(actions) - len(used), "needed_actions": needed_actions,
        "affected_found": flagged, "affected_listed": len(wanted),
        "unrelated_kept": kept, "unrelated_listed": len(expected["unrelated"]),
        "timeliness": timing}
