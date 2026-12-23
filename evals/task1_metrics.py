"""Task 1 measurements from saved benchmark runs.

Usage: python -m evals.task1_metrics results/baseline_all.json results/adaptive.json ...
Writes results/task1.csv, one row per case and results file.
"""
import csv
import json
import sys
from pathlib import Path


def measure(source: str, row: dict) -> dict:
    result = row.get("result") or {}
    trace = result.get("trace", [])
    usage = result.get("usage", {})
    calls = [e for e in trace if e["type"] == "tool_call"]
    asked = [(e["tool"], json.dumps(e["input"], sort_keys=True)) for e in calls]
    plans = [e for e in trace if e["type"] in ("plan", "delegated", "replanned")]
    steps = [e for e in trace if e["type"] == "step_finished"]
    chosen = {t for p in plans for s in p["steps"] for t in s["tools"]}
    used = {t for t, _ in asked}
    return {
        "results_file": Path(source).stem, "case": row["case_id"], "trial": row.get("trial", 1),
        "passed": row["passed"], "failed_checks": " ".join(row["failed_checks"]),
        "model_calls": usage.get("model_calls"), "failed_model_calls": usage.get("failed_model_calls"),
        "tool_calls": usage.get("tool_calls"), "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"), "seconds": usage.get("elapsed_seconds"),
        "repeated_tool_calls": len(asked) - len(set(asked)),
        "tool_errors": sum(e["type"] == "tool_result" and e["status"] == "error" for e in trace),
        "planned_steps": sum(len(p["steps"]) for p in plans),
        "blocked_steps": sum(e["status"] == "blocked" for e in steps),
        "replans": sum(e["type"] == "replanned" for e in trace),
        # Selection quality: of the tools the planner picked, how many were used.
        "tools_chosen": len(chosen), "chosen_and_used": len(chosen & used),
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    rows = [measure(f, row) for f in sys.argv[1:]
            for row in json.loads(Path(f).read_text(encoding="utf-8"))]
    out = Path("results/task1.csv")
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for name in dict.fromkeys(r["results_file"] for r in rows):
        mine = [r for r in rows if r["results_file"] == name]
        mean = lambda key: sum(r[key] or 0 for r in mine) / len(mine)
        print(f"{name:20} passed {sum(r['passed'] for r in mine)}/{len(mine)}  "
              f"model calls {mean('model_calls'):.1f}  tool calls {mean('tool_calls'):.1f}  "
              f"repeats {mean('repeated_tool_calls'):.1f}  seconds {mean('seconds'):.0f}")
    print(f"Saved {out}")
