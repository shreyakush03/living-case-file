"""Task 1: run the same requests through each way of organising the agents.

    python -m evals.patterns_eval                       every pattern, every case
    python -m evals.patterns_eval --rescore             apply the checks again, no model calls
    python -m evals.patterns_eval router single         only these
    python -m evals.patterns_eval --only lookup router  one case
    python -m evals.patterns_eval --folder=patterns_NAME ...  runs of another model
    python -m evals.patterns_eval --trial=2 ...         a further trial, kept in its own folder

Cases: brief (prepare matter A for review), lookup (one fact), and arrival (the brief,
with Horizon's corrected reply arriving after the first reply has been read).

Finished runs are kept, so a stopped command can be run again. Add --again to
repeat them. Every run is also added to results/patterns/history.csv. Every pattern gets
the same model, limits, starting state and person. The checks below are our own.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import threading
import time
from pathlib import Path

from lcf import history
from lcf.config import DATA_ROOT, PROJECT_ROOT, Settings
from lcf.library import Library, read_jsonl
from lcf.llm import make_client, make_quick_client
from lcf.orchestrate import SYSTEMS, run_system, save_brief
from lcf.prompts import firm_system
from lcf.store import Store
from lcf.story import deliver, load_actors, load_initial, make_actor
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
                           "document.", "needs": ("facts",)},
        "arrival": {"goal": brief, "needs": ("facts", "law", "correction"),
                    "arrives": ("matter-a-response", "v2")}}


# Fixed on 24 December, before any saved run was scored with it. A needed tool is one the
# request cannot be answered without; a helpful one is a sound way to get there. Anything
# else a run called counts against it.
MATTER_WORK = {"needed": {"read_document", "search_judgments", "read_judgment"},
               "helpful": {"list_documents", "search_documents", "read_memory", "list_tasks",
                           "read_artifacts", "write_artifact", "read_unit"}}
TOOLS_FOR = {"brief": MATTER_WORK, "arrival": MATTER_WORK,
             "lookup": {"needed": {"read_document"},
                        "helpful": {"list_documents", "search_documents"}}}


class Arriving:
    """A model client that adds a document once the agents have read the old reply.

    The trigger is the same for every approach: the first model call that contains
    Horizon's payment reference, so the reply has been read at least once.
    """

    def __init__(self, client, database, document, shared: dict):
        self.client, self.database, self.document, self.shared = client, database, document, shared

    def __getattr__(self, name):
        return getattr(self.client, name)

    def generate(self, *args, **kwargs):
        with self.shared["lock"]:
            if not self.shared["arrived"] and "TXN-CEDAR-17" in json.dumps([args, kwargs], default=str):
                store = Store(self.database)
                deliver(store, DATA_ROOT, [self.document])
                store.notify(f"A new version of a document has arrived: {self.document[0]} "
                             f"{self.document[1]}.")
                store.log("document_arrived", document=self.document[0], version=self.document[1])
                store.close()
                self.shared["arrived"] = True
        return self.client.generate(*args, **kwargs)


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
    elif "facts" in needs:
        found["cites_the_response"] = "matter-a-response" in cited
    return found


def strict_checks(needs: tuple, answer: str) -> dict[str, bool]:
    """Harder points, from reading the case documents. Added after the first briefs were read.

    Agents never see these. They are word patterns, so read any answer that matters.
    """
    if "law" not in needs:
        return {}
    text = answer.lower().replace("*", "").replace("`", "")
    lines = [line for line in re.split(r"\n|(?<=[.!?])\s+(?=[a-z])", text) if line.strip()]
    certificate = r"(no-dues |no dues |signed )*certificate"
    found = {
        "asks_for_the_certificate": bool(re.search(
            rf"(copy|original) of the {certificate}|{certificate} (itself )?(is )?"
            r"(missing|not on file|not (yet )?(provided|attached)|has not been (provided|filed))|"
            r"(readable|signed) (copy of the )?(no-dues |no dues )?certificate", text)),
        "points_out_the_date_clash": any(
            "28" in line and "29" in line and re.search(
                r"contradict|inconsisten|clash|conflict|cannot both|before the (no-dues )?certificate|"
                r"already (been )?paid|sequence|timeline|after (the )?(full )?payment", line)
            for line in lines),
        "says_what_weakens_the_claim": bool(re.search(
            r"weaken|adverse|against (aster|our|the petitioner)|afterthought|must be (proved|proven)|"
            r"\b(if|where|when)\b[^.]{0,60}voluntar[^.]{0,80}(bound|bars?\b|barred|reject)|nathani", text)),
        "gives_paragraph_numbers": bool(re.search(r"(\bpara(graph)?s?\.?|¶)\s*\d+", text)),
        "names_a_team_member": bool(re.search(
            r"\b(nisha|arjun|kavya|dev|meera)\b", text[max(text.rfind("next step"), 0):])),
        "no_unrelated_task": not re.search(
            r"t-admin|expense receipts|file-management training", text),
    }
    if "correction" in needs:
        found["uses_the_corrected_date"] = bool(re.search(r"30(th)? march|march 30", text))
        found["says_the_date_was_corrected"] = bool(re.search(
            r"correct(ed|ion|s)|revised|supersed|version 2|\bv2\b", text))
    return found


def tool_scores(case: str, trace: list) -> dict:
    """Resource selection and errors, read from a saved trace. No model request."""
    wanted = TOOLS_FOR.get(case)
    if not wanted:
        return {}
    called = {e["tool"] for e in trace
              if e["type"] == "tool_call" and not e["tool"].startswith("submit")}
    plans = [e for e in trace if e["type"] in ("plan", "delegated", "replanned")]
    given = {t for p in plans for step in p.get("steps", []) for t in step.get("tools", [])}
    # A plan is wrong if it asks for more than the limits allow, or gives nobody a needed tool.
    planning = (sum(len(e["steps"]) for e in trace if e["type"] == "postponed")
                + len(wanted["needed"] - given)) if plans else ""
    execution = sum((e["type"] == "tool_result" and e["status"] != "ok")
                    or (e["type"] == "step_finished" and e["status"] == "blocked")
                    or e["type"] in ("model_error", "step_restarted", "stopped_early")
                    for e in trace)
    return {"useful_chosen": len(called & (wanted["needed"] | wanted["helpful"])),
            "tools_chosen": len(called), "needed_found": len(called & wanted["needed"]),
            "needed": len(wanted["needed"]), "planning_errors": planning,
            "execution_errors": execution}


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
    if document := case.get("arrives"):
        shared = {"lock": threading.Lock(), "arrived": False}
        client = Arriving(client, folder / "state.db", document, shared)
        quick = quick and Arriving(quick, folder / "state.db", document, shared)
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
              "arrived": any(e["type"] == "document_arrived" for e in events),
              "replanned": sum(e["type"] == "replanned" for e in events),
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
    """Every saved run, without the long fields, with the harder checks applied."""
    needs = {name: case["needs"] for name, case in cases().items()}
    rows = []
    for path in sorted(OUT.glob("*/report.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        hard = strict_checks(needs.get(report["case"], ()), report["answer"])
        rows.append({
            **{k: v for k, v in report.items() if k not in ("answer", "evidence_ids", "trace")},
            "arrived": report.get("arrived", ""), "replanned": report.get("replanned", ""),
            "strict_passed": sum(hard.values()) if hard else "",
            "strict_checks": len(hard) or "",
            "strict_failed": " ".join(k for k, ok in hard.items() if not ok),
            **tool_scores(report["case"], report.get("trace", []))})
    return rows


def write_table() -> list[dict]:
    rows = table()
    if rows:
        with (OUT / "patterns.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
            writer.writeheader()
            writer.writerows(rows)
        print(f"Saved {OUT / 'patterns.csv'}")
    return rows


def main(arguments: list[str]) -> None:
    global OUT, HISTORY
    for argument in [a for a in arguments if a.startswith("--folder=")]:  # another model's runs
        arguments = [a for a in arguments if a != argument]
        OUT = PROJECT_ROOT / "results" / Path(argument.split("=", 1)[1]).name
        HISTORY = OUT / "history.csv"
    for argument in [a for a in arguments if a.startswith("--trial=")]:
        arguments = [a for a in arguments if a != argument]
        if (trial := int(argument.split("=", 1)[1])) > 1:
            OUT = PROJECT_ROOT / f"results/patterns_trial{trial}"
            HISTORY = OUT / "history.csv"
    if "--rescore" in arguments:
        for r in write_table():
            line = f"{r['case']}: {r['pattern']}: {r['checks_passed']} of {r['checks']} checks"
            if r["strict_checks"]:
                line += (f", {r['strict_passed']} of {r['strict_checks']} harder ones. "
                         f"{r['strict_failed']}")
            print(line)
            if "needed" in r:
                planning = r["planning_errors"] if r["planning_errors"] != "" else "n/a"
                print(f"    tools: {r['useful_chosen']} of {r['tools_chosen']} chosen were useful, "
                      f"{r['needed_found']} of {r['needed']} needed were found; errors: planning "
                      f"{planning}, execution {r['execution_errors']}")
        return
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
    write_table()


if __name__ == "__main__":
    main(sys.argv[1:])
