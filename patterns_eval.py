"""Task 1: run the same requests through each way of organising the agents.

    python patterns_eval.py                       every pattern, both cases
    python patterns_eval.py router single         only these
    python patterns_eval.py --only lookup router  one case

Finished runs are kept, so a stopped command can be run again. Add --again to
repeat them. Every run is also added to results/patterns/history.csv. Every pattern gets
the same model, limits, starting state and person. The checks below are our own.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time

from lcf import history
from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.library import Library, read_jsonl
from lcf.llm import make_client, make_quick_client
from lcf.orchestrate import SYSTEMS, run_system, save_brief
from lcf.prompts import firm_system
from lcf.store import Store
from lcf.story import load_actors, load_initial, make_actor
from lcf.tools import MATTER_TOOLS, ToolError, Tools

OUT = PROJECT_ROOT / "results/patterns"
HISTORY = OUT / "history.csv"
MODEL_CALLS, TOOL_CALLS, SECONDS = 30, 60, 420
FILE = {"matter-a-petition", "matter-a-response"}


def cases() -> dict[str, dict]:
    brief = next(r["text"] for r in read_jsonl(DATA_ROOT / "story/requests.jsonl")
                 if r["request_id"] == "S01")
    return {  # Nisha asks; Arjun does the work, with Arjun's access
        "brief": {"goal": brief, "needs": ("facts", "law")},
        "lookup": {"goal": "What does Horizon's current response say about payment? Cite the "
                           "document.", "needs": ("facts",)}}


def checks(needs: tuple, result: dict) -> dict[str, bool]:
    """Simple facts about the result that anyone can confirm by opening it."""
    text, cited = result["answer"].lower(), set(result["evidence_ids"])
    found = {"finished": result["outcome"] in ("success", "abstained")}
    if "law" in needs:
        found["cites_both_sides"] = FILE <= cited
        found["states_both_amounts"] = all(re.search(a, text) for a in ("80,?000", "4,?80,?000|480,?000"))
        found["cites_an_opened_judgment"] = bool({c for c in cited if not c.startswith("matter-")})
        found["says_what_is_missing"] = bool(re.search(r"missing|not (yet )?(on file|provided)|outstanding", text))
        found["gives_next_steps"] = "next step" in text
        found["no_unconfirmed_citation"] = "citations not found" not in text
    else:
        found["cites_the_response"] = "matter-a-response" in cited
    return found


def run_one(system: str, name: str, case: dict, library, client, quick, on_step=None,
            again=False) -> dict:
    folder = OUT / f"{name}-{system}-{client.model}".replace(":", "_").replace("/", "_")
    if (folder / "report.json").exists() and not again:
        return json.loads((folder / "report.json").read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)
    store = Store(folder / "state.db")
    store.wipe()
    load_initial(store, DATA_ROOT)
    person = load_actors(DATA_ROOT)["arjun"]
    actor = make_actor(person)
    store.set_value("actor", actor.to_dict())
    tools = Tools(store, actor, available=MATTER_TOOLS, library=library, matter="A",
                  max_calls=TOOL_CALLS)
    first, started = len(store.trace()), time.time()
    result = run_system(system, store, tools, client, run_id=name, goal=case["goal"],
                        max_model_calls=MODEL_CALLS, deadline=started + SECONDS, on_step=on_step,
                        system_prompt=firm_system(person["name"], person["role"]),
                        quick_client=quick)
    seconds, events = time.time() - started, store.trace()[first:]
    if name == "brief" and result["outcome"] != "failed":
        try:
            save_brief(tools, result, events)
        except ToolError as error:
            store.log("brief_not_saved", reason=str(error))
    calls = [(e["tool"], json.dumps(e["input"], sort_keys=True)) for e in events
             if e["type"] == "tool_call"]
    agents = [e["agent"] for e in events if e["type"] == "step_finished"]
    done, usage = checks(case["needs"], result), store.usage()
    report = {"case": name, "pattern": system, "model": client.model, "outcome": result["outcome"],
              "checks_passed": sum(done.values()), "checks": len(done),
              "failed_checks": " ".join(k for k, ok in done.items() if not ok),
              "agents": " ".join(agents),
              "blocked_steps": sum(e["type"] == "step_finished" and e["status"] == "blocked"
                                   for e in events),
              "postponed_steps": sum(len(e["steps"]) for e in events if e["type"] == "postponed"),
              "model_calls": usage["model_calls"], "tool_calls": usage["tool_calls"],
              "repeated_tool_calls": len(calls) - len(set(calls)),
              "input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
              "seconds": round(seconds, 1), "answer": result["answer"],
              "evidence_ids": result["evidence_ids"], "trace": events}
    store.close()
    if re.search(r"per ?day", json.dumps(events), re.I) and result["outcome"] == "failed":
        raise SystemExit("The model's daily quota ran out. Run the same command again later.")
    (folder / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                        encoding="utf-8")
    history.add(HISTORY, [{**report, "source": "patterns_eval", "person": "arjun"}])
    return report


def table() -> list[dict]:
    """Every saved run, without the long fields."""
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(OUT.glob("*/report.json"))]
    return [{k: v for k, v in r.items() if k not in ("answer", "evidence_ids", "trace")}
            for r in rows]


def main(arguments: list[str]) -> None:
    again = "--again" in arguments
    arguments = [a for a in arguments if a != "--again"]
    recorded = any(r["source"] == "patterns_eval" for r in history.read(HISTORY))
    if not recorded and (earlier := table()):  # runs saved before there was a record
        history.add(HISTORY, [{**r, "source": "patterns_eval", "person": "arjun",
                               "run_at": "earlier"} for r in earlier])
    wanted = cases()
    if arguments[:1] == ["--only"]:
        wanted = {arguments[1]: wanted[arguments[1]]}
        arguments = arguments[2:]
    systems = arguments or list(SYSTEMS)
    if set(systems) - set(SYSTEMS):
        sys.exit(f"Choose from: {', '.join(SYSTEMS)}")
    settings = Settings.from_env()
    library, client, quick = Library(DATA_ROOT), make_client(settings), make_quick_client(settings)
    for name, case in wanted.items():
        for system in systems:
            print(f"{name}: {system} ...", flush=True)
            r = run_one(system, name, case, library, client, quick, again=again)
            print(f"   {r['outcome']}, {r['checks_passed']} of {r['checks']} checks, "
                  f"{r['model_calls']} model calls, {r['seconds']} seconds. {r['failed_checks']}")
    rows = table()
    with (OUT / "patterns.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {OUT / 'patterns.csv'}")


if __name__ == "__main__":
    main(sys.argv[1:])
