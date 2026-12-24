# Checkpoint

Updated 24 December 2026, about 1:00 PM IST. Deadline 28 December 11:00 AM IST.

## Done
- Tasks 1 and 2 built and measured (one trial each). See docs/FINDINGS.md.
- Task 3 built: four strategies, "auto" mode, verifier, API, n8n, app, engine audit. 74 tests passed with a scripted model; no real model has run the latest engine.
- Task 4 phases 1 to 3: docs/TASK4_RESEARCH.md. Plan: docs/TASK4_PLAN.md.

## Waiting on Shreya
- Approve the Task 4 direction.

## Pending, in order
1. After 1:30 PM IST: `free_model.py gemini`, then `python -m evals.research_benchmark` (16 runs), then `python -m evals.unseen_questions`.
2. Task 4 build (after approval): approvals and duplicates, links, assertions, gate, case 2, scorer, six runs.
3. Task 5.
4. 36 common-case runs; two frozen stress cases; results.csv; README.
5. Handwritten report and video (Shreya's own work).

## Blockers and risks
- Free Gemini quota: 500 requests a day.
- Two safety gaps in approval and duplicate checks (docs/TASK4_RESEARCH.md, 2.2). Not fixed.
- Common cases passed only 5 to 7 of 12 in the saved runs of 22 December.

## Where things are
Code: `lcf/`, `api/`, `ui/`, `n8n/`, `evals/`, `tests/`. Data is read-only: `VAIDH_Agentic_AI_Data_230/`. Never give the agent `common/expected.json` or `research/reference_evidence.json`.
