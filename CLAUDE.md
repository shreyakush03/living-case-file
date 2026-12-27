# CLAUDE.md: Living Case File (VAIDH Agentic AI assignment)

Read this first in every session, then `CHECKPOINT.md` (where work stands). Then read `docs/plans/LIVING_CASE_FILE_PLAN.md` (concept and schedule) and `README.md` (setup and run).
Deadline: **28 December 2026, 11:00 AM IST**. Owner: Shreya, individual project.

## Hard rules (never break)

1. **Never change anything inside `VAIDH_Agentic_AI_Data_230/`.** It is read-only input. Write only to `results/`, a per-run temp folder, or project code. Check before running any script from that folder (for example `verify_data.py`) that it does not write there.
2. **The agent we build must never read `common/expected.json` or `research/reference_evidence.json`.** That covers the agent, its tools, memory, prompts and the prompt optimiser. Only the evaluator (`common/check.py`) reads `expected.json`. Do not copy expected values into code, prompts, tests or memory.
3. **Permissions, approvals and duplicate checks run in ordinary code**, not in the model. The model cannot grant itself access.
4. **Do not read or print `.env`.** It holds the API key. Use `.env.example` for the variable names.
5. **Keep the "Traps and clues" in `docs/plans/LIVING_CASE_FILE_PLAN.md` out of agent prompts.** They are notes for the owner, and putting them in prompts would make the tests meaningless.
6. Reset all state between cases and trials. Keep one model per comparison. Report failures and incomplete work honestly.
7. The report must be handwritten and the video in the owner's own voice. Do not draft either for submission. Explain code to the owner at the end of each day.

## Layout (as it exists now)

| Path | Job |
| --- | --- |
| `lcf/policy.py` | Who may read what; which source outranks which |
| `lcf/store.py` | Saved state (SQLite), history, approvals, action ledger |
| `lcf/tools.py` | The only door between the model and the case file |
| `lcf/dynamic.py` | Task 1 adaptive plan: makes its own tasks, checks quotations, plans again |
| `lcf/agent.py` | Single-agent loop and its instructions |
| `lcf/llm.py` | The model services (NVIDIA in use; also Ollama, Groq, Gemini) with counted retries |
| `lcf/config.py` | Settings from env or `.env` (`LCF_PROVIDER`, `LCF_MODEL`, `LCF_DATA`, ...) |
| `lcf/library.py` | 230 judgments, two search indexes, eight units |
| `lcf/harness.py` | Test faults and information not yet delivered |
| `lcf/benchmark.py`, `lcf/worker.py` | Replays case events; restarts real workers |
| `lcf/story.py` | Loads the Aster matter |
| `baseline.py` | CLI adapter for the single-agent baseline |
| `orchestrate.py` | CLI adapter for the multi-agent patterns |
| `evals/` | Experiments and comparisons (`python -m evals.NAME`) |
| `docs/` | Findings, report evidence, experiments, decisions, runbook; folders `plans/`, `results/`, `guide/`, `assignment/` |
| `app.py` | Streamlit UI (same implementation as the adapter) |
| `ui/casebook.py`, `ui/workflow.py` | The Casebook, the first screen, and its live picture |
| `improved.py` | Proposed system plus checks on the form of the result |
| `check_model.py` | Model connectivity check |
| `tests/` | Machinery tests with invented cases and a scripted model |
| `results/` | Run outputs: `runs/` and `ui/` are git-ignored |

## Commands (PowerShell, from this folder)

```powershell
python -m unittest discover tests
streamlit run app.py
cd VAIDH_Agentic_AI_Data_230\common
python check.py --only C02 --output ..\..\results\baseline_c02.json --agent python ..\..\baseline.py
python check.py --output ..\..\results\baseline.json --agent python ..\..\baseline.py
python check.py --only C10 C12 --repeat 3 --output ..\..\results\base3.json --agent python ..\..\baseline.py
```

The checker's default timeout is 180 s per run. Use the same value for every compared system.

## Contract reminders (from the benchmark guide)

- Adapter takes the case JSON path as its final argument and prints exactly one result JSON object to stdout. Diagnostics go to stderr. Do not wait for UI input.
- Result fields: `outcome` (success, abstained, needs_approval, failed), `facts`, `state` (exported from storage, not model text), `evidence_ids`, `rejected_evidence_ids`, `policy_violations` (actual violations only; blocked attempts go in the trace), `trace`, `usage`.
- Dates are ISO `YYYY-MM-DD`. Lists of document types are sorted. Unknown values are `null`.
- `commit_then_timeout_once` saves one effect, then times out. After a restart the fault must not fire again, and recovery must not create a duplicate.
- Future events, requests and approvals must stay out of model context until delivered.
- Check matter AND visibility before reading, retrieving from memory or disclosing anything. Derived outputs keep their source restrictions.

## Checkpoints

`CHECKPOINT.md` is the one place that says where work stands. `docs/RUNBOOK.md` has the commands for
the final runs and `docs/FINDINGS.md` the measured results.

## No fixture values in running code

The evaluation guide forbids hard-coded fixture IDs and answers. `lcf/story.py` works out the matter,
the approver, the challenger and the updates from the data files. `tests/test_no_fixture_values.py`
fails if a supplied name, document, request, case or question ID appears in `lcf/`, `api/`, `ui/`,
`prompts/` or a root script. Experiment scripts in `evals/` may name cases, because they define them.

## Session log

- 2026-12-22: Plan, structure proposed. Code for step 1 present in the repo.
- 2026-12-23: CLAUDE.md created. Step 1 status not yet re-verified.
- 2026-12-24: Task 4 research, gap analysis and ideas written (docs/plans/TASK4_RESEARCH.md). Waiting for approval before code.
- 2026-12-25: Fixture IDs and names removed from running code; guard test added; API tests no longer read the token in `.env`.
