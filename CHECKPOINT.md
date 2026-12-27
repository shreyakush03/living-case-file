# Checkpoint

Updated 25 December 2026, 2:30 PM IST. Deadline 28 December 11:00 AM IST.

## Done
- Tasks 1 to 5 built. Tasks 1 and 2 measured (one trial each), see docs/FINDINGS.md.
- The improvement plan of 24 December (project files, `improvement_plan/PLAN.md`), items 1 to 10, is
  coded on branch `claude/project-thread-lpf7yz`: court search shows the passage it found; Task 4
  reading faults; separate baseline, manual and proposed; better optimiser; cases S3 and S4; separate
  judge model; Task 1 tool scores; evidence ZIP.

- 25 December: names, document IDs and dates from the supplied data removed from the running code
  (`tests/test_no_fixture_values.py` guards this). The Task 3 prompts no longer use people's names, so
  Task 3 runs from before this change must not be mixed with new ones. All test files pass in `.venv`.

- 25 December: results from before the fixes moved to `results/before_fix/`; `EXPERIMENTS.md` and
  `DECISIONS.md` moved to `docs/`.

## Pending, in order
1. Done 25 Dec: Task 5 on Gemini, all steps (docs/FINDINGS.md). labels.csv: three labels changed by Claude and confirmed by Shreya; C06 and C07 rows are
   judgement calls, still to be confirmed.
2. Done 25 Dec: Task 3 (16 of 16) and Task 4 (5 of 6) on Kaggle with `qwen3.5:9b`. The adaptive story run
   stopped at S10. Optional: one complete rerun, reporting both.
3. 27 Dec: metamorphic tests, second trials, `python -m evals.package_evidence`.
4. Done 25 Dec: README, docs/FINDINGS.md and docs/REPORT_EVIDENCE.md hold the Task 3 and 4 results.
5. Handwritten report, video and contribution line (Shreya's own work).

## Blockers and risks
- Free Gemini quota: 500 requests a day.
- Results from before the fixes must be moved aside, not mixed with new ones.
- The silence watch (promised items that never arrive) is not built.

## Where things are
Code: `lcf/`, `api/`, `ui/`, `n8n/`, `evals/`, `tests/`. Data is read-only: `VAIDH_Agentic_AI_Data_230/`. Never give the agent `common/expected.json` or `research/reference_evidence.json`.
