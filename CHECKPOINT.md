# Checkpoint

Updated 25 December 2026, early morning IST. Deadline 28 December 11:00 AM IST.

## Done
- Tasks 1 to 5 built. Tasks 1 and 2 measured (one trial each), see docs/FINDINGS.md.
- The improvement plan of 24 December (project files, `improvement_plan/PLAN.md`), items 1 to 10, is
  coded on branch `claude/project-thread-lpf7yz`: court search shows the passage it found; Task 4
  reading faults; separate baseline, manual and proposed; better optimiser; cases S3 and S4; separate
  judge model; Task 1 tool scores; evidence ZIP.

## Pending, in order
1. 25 Dec after 1:30 PM IST: C04, C06, C07, C09, C11 on the proposed system, then all of Task 5.
2. 26 Dec: Task 3 (16 runs), then Task 4 (six runs).
3. 27 Dec: metamorphic tests, second trials, `python -m evals.package_evidence`.
4. Check labels.csv; write the results into docs/FINDINGS.md, docs/REPORT_EVIDENCE.md and the README.
5. Handwritten report, video and contribution line (Shreya's own work).

## Blockers and risks
- Free Gemini quota: 500 requests a day.
- Results from before the fixes must be moved aside, not mixed with new ones.
- The silence watch (promised items that never arrive) is not built.

## Where things are
Code: `lcf/`, `api/`, `ui/`, `n8n/`, `evals/`, `tests/`. Data is read-only: `VAIDH_Agentic_AI_Data_230/`. Never give the agent `common/expected.json` or `research/reference_evidence.json`.
