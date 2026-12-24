# CLAUDE.md: Living Case File (VAIDH Agentic AI assignment)

Read this first in every session, then `CHECKPOINT.md` (where work stands). Then read `docs/LIVING_CASE_FILE_PLAN.md` (concept and schedule) and `README.md` (setup and run).
Deadline: **28 December 2026, 11:00 AM IST**. Owner: Shreya, individual project.

## Hard rules (never break)

1. **Never change anything inside `VAIDH_Agentic_AI_Data_230/`.** It is read-only input. Write only to `results/`, a per-run temp folder, or project code. Check before running any script from that folder (for example `verify_data.py`) that it does not write there.
2. **The agent we build must never read `common/expected.json` or `research/reference_evidence.json`.** That covers the agent, its tools, memory, prompts and the prompt optimiser. Only the evaluator (`common/check.py`) reads `expected.json`. Do not copy expected values into code, prompts, tests or memory.
3. **Permissions, approvals and duplicate checks run in ordinary code**, not in the model. The model cannot grant itself access.
4. **Do not read or print `.env`.** It holds the API key. Use `.env.example` for the variable names.
5. **Keep the "Traps and clues" in `docs/LIVING_CASE_FILE_PLAN.md` out of agent prompts.** They are notes for the owner, and putting them in prompts would make the tests meaningless.
6. Reset all state between cases and trials. Keep one model per comparison. Report failures and incomplete work honestly.
7. The report must be handwritten and the video in the owner's own voice. Do not draft either for submission. Explain code to the owner at the end of each day.

## Layout (as it exists now)

| Path | Job |
| --- | --- |
| `lcf/policy.py` | Who may read what; which source outranks which |
| `lcf/store.py` | Saved state (SQLite), history, approvals, action ledger |
| `lcf/tools.py` | The only door between the model and the case file |
| `lcf/agent.py` | Single-agent loop and its instructions |
| `lcf/llm.py` | Gemini and Ollama with counted retries |
| `lcf/config.py` | Settings from env or `.env` (`LCF_PROVIDER`, `LCF_MODEL`, `LCF_DATA`, ...) |
| `lcf/library.py` | 230 judgments, two search indexes, eight units |
| `lcf/harness.py` | Test faults and information not yet delivered |
| `lcf/benchmark.py`, `lcf/worker.py` | Replays case events; restarts real workers |
| `lcf/story.py` | Loads the Aster matter |
| `baseline.py` | CLI adapter for the single-agent baseline |
| `orchestrate.py` | CLI adapter for the multi-agent patterns |
| `evals/` | Experiments and comparisons (`python -m evals.NAME`) |
| `docs/` | Plan, findings, reviews and the assignment sheet |
| `app.py` | Streamlit UI (same implementation as the adapter) |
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

Status key: `[x]` done and verified, `[~]` reported done but not re-verified this session, `[ ]` not done.
Update this list at the end of each work session, and note the date.

### 23 December: foundation
- [~] Data tools: library, search, eight units (`lcf/library.py`)
- [~] Permission checks (`lcf/policy.py`)
- [~] Saved state and ledger (`lcf/store.py`)
- [~] Action sandbox and faults (`lcf/tools.py`, `lcf/harness.py`)
- [~] Benchmark adapter and worker restart (`lcf/benchmark.py`, `lcf/worker.py`, `baseline.py`)
- [~] Single-agent baseline (`lcf/agent.py`)
- [ ] `python -m unittest discover tests` passes (run and record the result)
- [ ] Baseline passes a single case end to end (`--only C02`)
- [ ] Baseline run on all 12 cases, output saved to `results/baseline.json`
- [ ] Baseline C10 and C12 three-trial repeat, saved to `results/base3.json`
- [ ] A test proves the agent cannot open `expected.json` or `reference_evidence.json`
- [ ] Owner walkthrough of the day's code

### 24 December: Tasks 1 and 2, first ripple view
- [ ] Planner with task graph, parallel and sequential steps, stopping rule
- [ ] Versioned case file memory, with correction and deletion
- [ ] Ripple view on screen
- [ ] Orchestration comparison (single agent, fixed sequence, parallel specialists, adaptive planner)
- [ ] Memory comparison (recent history, full history, plain search, versioned) and two model settings

### 25 December: Tasks 3 and 4
- [ ] Investigation strategies on R01 and R02, with opposing counsel and both retrieval profiles
- [ ] Reactive, proactive and adaptive workflows using `story/evaluation_windows.json`
- [ ] Crash and restart test in all three workflows

### 26 December: Task 5, then freeze
- [ ] Failure labeller, prompt optimiser with rollback
- [ ] Two custom stress cases written and frozen before any prompt tuning
- [ ] Evaluator comparison on frozen traces
- [ ] Component ablation (opposing counsel) and reduced-budget comparison
- [ ] Prompts frozen, experiments started

### 27 to 28 December: finish
- [ ] 36 common-case runs complete (12 baseline, 12 proposed, 12 repeats of C10 and C12)
- [ ] Token and cost figures recorded for every comparison
- [ ] README states the replay command and how reviewers inspect saved state
- [ ] Reused work and own contribution identified in the README
- [ ] Handwritten report (owner) and 3 to 5 minute video (owner)
- [ ] Links checked and form submitted before 11:00 AM IST on 28 December

## Open issues to resolve

- `README.md` says `submit_result` lists answer-field names "taken from `common/expected.json`". The benchmark guide allows reading it during development to learn field shapes, but confirm that no expected value or label has leaked into code, prompts or tests, and keep the list of field names as plain keys only.
- Model name in `lcf/config.py` (`gemini-3.5-flash-lite`) and the plan's `gemini-3.8-flash` differ. Pick one and keep it fixed within each comparison.

## Session log

- 2026-12-22: Plan, structure proposed. Code for step 1 present in the repo.
- 2026-12-23: CLAUDE.md created. Step 1 status not yet re-verified.
- 2026-12-24: Task 4 research, gap analysis and ideas written (docs/TASK4_RESEARCH.md). Waiting for approval before code.
