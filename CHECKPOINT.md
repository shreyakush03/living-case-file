# Checkpoint

Updated 24 December 2026, about 2:20 PM IST. Deadline 28 December 11:00 AM IST.

## Done
- Tasks 1 and 2 built and measured (one trial each). See docs/FINDINGS.md.
- Task 3 built: four strategies, "auto" mode, verifier, API, n8n, app, engine audit. The 16-run benchmark ran on the audited engine.
- Task 4 built: safety fixes, `lcf/watch.py`, three workflows, second case, scorer, Matter inbox. Tested with a stand-in model only.

## Pending, in order
1. Task 3 benchmark: done, 16 of 16 (docs/FINDINGS.md).
2. Task 4 first real run done, two faults fixed. Rerun `python -m evals.story_eval` after the quota resets (25 Dec, 1:30 PM IST), then `python -m evals.unseen_questions`.
3. Task 5: built. Run `python -m evals.experiments all`, then check results/task5/gemini-3.5-flash-lite/labels.csv.
4. (Included in step 3: 36 common-case runs, stress cases, results.csv.) README updated; owner writes the contribution line.
5. Handwritten report and video (Shreya's own work).

## Blockers and risks
- Free Gemini quota: 500 requests a day.
- Common cases passed only 5 to 7 of 12 in the saved runs of 22 December.
- Task 4 H2 (adaptive saves 30% of requests) is likely to fail. See EXPERIMENTS.md.
- The silence watch (promised items that never arrive) is not built.

## Where things are
Code: `lcf/`, `api/`, `ui/`, `n8n/`, `evals/`, `tests/`. Data is read-only: `VAIDH_Agentic_AI_Data_230/`. Never give the agent `common/expected.json` or `research/reference_evidence.json`.
