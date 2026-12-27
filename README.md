# Living Case File

An agent for a law firm that keeps every fact and action tied to its source.

**Status (25 December 2026):** all five tasks are built and measured. Tasks 1, 2 and 5 ran on
Gemini, Tasks 3 and 4 on `qwen3.5:9b` on Kaggle, so their scores are not comparable. One of the six
Task 4 runs stopped before its last request. Most results are one run each. `docs/FINDINGS.md` says what was measured and
`docs/REPORT_EVIDENCE.md` lists the numbers and files for each report question.
New here? Read `docs/BEGINNER_GUIDE.pdf`.

## Frameworks

LangChain (`create_agent`) runs the single agent, the planner and the final writer
(`lcf/langchain_agent.py`). CrewAI runs the specialist agents (`lcf/crew.py`). Model calls go
through our own client and every tool call through `lcf/tools.py`, so permissions, call limits
and the trace do not depend on either framework. CrewAI telemetry and trace upload are off.
Install with `pip install -r requirements.txt` on Python 3.10 to 3.13, ideally in `.venv`.

## Ways of organising the agents (Task 1)

`single`, `sequential`, `parallel`, `router`, `evaluator`, `hierarchical` and `orchestrator`, all in
`lcf/orchestrate.py` (the flow runs as a LangGraph graph), with the agents and their tools in `lcf/agents.py`. Choose one on the Ask
tab, or compare them: `python -m evals.patterns_eval` (see `docs/TASK1_PLAN.md`). Every run is added to
`results/patterns/history.csv`; `--again` repeats a saved run. `--rescore` applies the checks again to saved runs without model calls.

## Memory and learning (Task 2)

Five strategies in `lcf/memory.py`: `casefile` (ours), `recent`, `full`, `search` and `summary`.
`lcf/loop.py` recalls, works, records and learns as a LangGraph graph. SQLite holds the records.
`lcf/vectors.py` finds similar passages with LanceDB and FastEmbed on this computer; the model
(about 70 MB) is downloaded on first use. See `docs/TASK2_PLAN.md`.

```powershell
python -m evals.memory_eval casefile recent        # start with these two
python -m evals.memory_eval                        # all five; finished requests are kept
python -m evals.memory_eval forget                 # delete a fact, check it stays deleted
python -m evals.memory_eval transfer               # lessons on an unfamiliar matter B request
$env:LCF_MODEL="another-model"; python -m evals.memory_eval casefile   # second model
```

Results go to `results/task2/`: `summary.csv`, `requests.csv`, and each answer with its context.

## Folders

| Folder | What is in it |
| --- | --- |
| root | The app (`app.py`), the checker adapters (`baseline.py`, `proposed.py`, `orchestrate.py`), `check_model.py` and setup files |
| `lcf/` | The agents, orchestration, permissions, state and search |
| `evals/` | Experiments and comparisons, run from the root as `python -m evals.NAME` |
| `tests/` | Machinery tests with a scripted model |
| `docs/` | Plan, findings, brief review, and the assignment sheet in `docs/assignment/` |
| `prompts/`, `stress/` | Inputs for the Task 5 experiments |
| `api/`, `ui/`, `n8n/` | The API, the app's screens and the n8n workflows |
| `kaggle_run/` | Runs Tasks 3 and 4, or Task 5, on an open model on Kaggle (steps in `docs/RUNBOOK.md`) |
| `results/` | Run outputs. `before_fix/` holds runs made before the fixes of 24 and 25 December, kept as evidence and never mixed with new ones |

## Set up

**1. Add the data.** The assignment data is not in this repository. Put the supplied folder
`VAIDH_Agentic_AI_Data_230` inside this one, next to `app.py`, so that
`VAIDH_Agentic_AI_Data_230/story/characters.json` exists. To keep it elsewhere, set `LCF_DATA` to its
full path.

**2. Install.** Python 3.10 to 3.13. In this folder, on Windows PowerShell (about 7 minutes):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process RemoteSigned` first.

**3. Add your key.** Put your Gemini key in `.env` as `GEMINI_API_KEY`. For the Autonomous
investigation tab, also set `LCF_API_TOKEN` to any 16 or more characters. To use a free model on your own computer instead, install Ollama and run `python free_model.py local`. `python free_model.py gemini` goes back.
Meaning-based search is optional: `pip install sentence-transformers`.

## Run

```powershell
python -m unittest discover tests    # several minutes; needs no key
streamlit run app.py
```

Run the 12 common cases:

```powershell
cd VAIDH_Agentic_AI_Data_230\common
python check.py --output ..\..\results\baseline.json --agent python ..\..\baseline.py
```

Try one case first by adding `--only C02` before `--agent`. Each run saves its
state, trace and report in `results/runs`. Every case starts in a new folder. To
reset the screen, press **Reset the matter**.

## Task 3: the investigation system

    python -m evals.research_benchmark              # 4 strategies x R01, R02 x 2 retrieval profiles
    python -m evals.research_benchmark --summary    # tables from saved scores, no model calls

In the app, the **Autonomous Investigation** section runs a question and shows the trace. It and
n8n call the same API, which needs `LCF_API_TOKEN` (16 characters or more) in `.env`:

    python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
    python n8n/setup.py          # needs Docker Desktop: starts n8n and imports the workflows
    streamlit run app.py

Restart the API after `setup.py`. n8n is at http://127.0.0.1:5678. See
`docs/TASK3_ARCHITECTURE.md` for each part and each workflow.

## Task 4: the proactive matter assistant

    python -m evals.story_eval              # reactive, proactive and adaptive, on both cases
    python -m evals.story_eval adaptive     # one workflow
    python -m evals.story_eval noisy_week   # one case

A finished run is not repeated, so the same command carries on after a quota stop. To run
again from the start, delete its folder under `results/workflow/`.

**What it does with a new document** (`lcf/watch.py`):

1. **Read.** The model lists who says what, each with an exact quotation that code checks.
2. **Compare.** Code decides whether this replaces what the file holds or only disputes it.
3. **Affect.** Code finds saved work that rests on the old value.
4. **Decide.** The model proposes new, changed or cancelled actions, or asks a question. Code
   checks each one. Nothing is saved until a person approves it.

*Reactive* does this only when someone asks, *proactive* for every update, and *adaptive*
only when an update could move something the file relies on.

In the app, **Matter inbox** lets you deliver the updates yourself and approve or reject.
**Story runs** compares finished runs. Each reviewable run keeps `report.json` (every review,
turn and trace event) and `state.db` (saved work) in its folder.

`evals/cases/story` holds our own checked list of what each window needs.
`evals/cases/noisy_week` is a second case we invented, with its list. Only the scorer
(`evals/workflow_score.py`) opens the lists.

## Task 5: judging runs and improving instructions

    python -m evals.experiments all

One command for every step: the three prompt conditions, the 36 common-case runs (baseline
`baseline.py`, proposed `proposed.py`), the memory ablation, the smaller call budget, the four
evaluators and `results/results.csv`. Finished runs are kept, so after a quota stop run the same
command again. A step can also be run alone: `prompts`, `benchmark`, `ablation`, `budget`,
`evaluators`, `table`.

- **Development cases:** C02, C04, C07, C09. The optimiser is told only what happened at run time
  (`lcf/evaluate.py`). The supplied checker's pass or fail decides whether a change is kept.
- **Final cases:** `stress/`, committed on 23 December and never used for tuning.
- **Kept instructions:** `prompts/automatic.txt`, written by the run. `prompts/manual.txt` is ours.
- **Labels:** before trusting the evaluator scores, check `results/task5/gemini-3.5-flash-lite/labels.csv`, correct any
  wrong one, and run `evaluators` again (saved judgements are reused). Everything for Task 5 is kept in a folder
  per model under `results/task5/`.

**Result on `gemini-3.5-flash-lite`:** baseline 7 of 12 common cases, proposed 8 of 12. That one-case
lead was not stable between runs. The optimiser rejected every rule it tried, so the automatic prompt
is the same as the original. The checker's scores include cases failed only over a field name; see
`docs/FINDINGS.md`.

## Models, tokens and cost

The default and compared model is `gemini-3.5-flash-lite` (free tier, no temperature set).
`python free_model.py gemini|groq|nvidia|local` changes it. Results for different models are not
mixed. Every run records its model, calls and tokens. `estimated_usd` in `results/results.csv`
(from `python -m evals.experiments table`) is what those tokens would cost at the paid list price
in `lcf/pricing.py`; nothing was paid. Older saved runs keep their tokens, so they are priced too.

## Inspecting saved state

Each run keeps a `state.db` (SQLite) next to its report: records and their history, approvals,
proposals, the action ledger and the trace. Benchmark runs are under `results/runs/`, Task 4
under `results/workflow/`, Task 3 under `results/benchmark/`. The result JSON carries the same
`state`, `ledger` and `trace`.

## Reused work and our own

**Reused:** the supplied dataset, its checker and its saved analyses and vectors; the Python
libraries in `requirements.txt` (LangChain, LangGraph, CrewAI, FastAPI, Streamlit, LanceDB,
FastEmbed, NumPy); n8n; and hosted or local language models. The code was written with an AI
coding assistant (Claude Code).

**Built for this project:** the permission, approval and ledger layer; the single agent's tools
and the orchestration patterns; the memory strategies; the investigation graphs and claim
verifier; the change-watching workflows; the evaluators, prompt optimiser with rollback, stress
cases and experiment scripts.

**My own contribution:** _to be written by the owner._

## How it fits together

| File | Job |
| --- | --- |
| `lcf/policy.py` | Who may read what; which source outranks which |
| `lcf/store.py` | Saved state, history, approvals and the ledger of actions |
| `lcf/tools.py` | The only door between the model and the case file |
| `lcf/agent.py` | The single-agent loop and its instructions |
| `lcf/llm.py` | Gemini and Ollama, with counted retries |
| `lcf/library.py` | 230 judgments, two search indexes, eight units |
| `lcf/harness.py` | Test faults and information that has not arrived yet |
| `lcf/benchmark.py`, `lcf/worker.py` | Plays case events and restarts real workers |
| `lcf/story.py` | Loads the Aster matter |

## Design choices to know

- **Permissions and approvals are code.** An action runs only if its approval
  matches exactly and the source is still current. This is checked at each write.
- **A crash cannot duplicate an action.** The effect and its ledger row are saved
  in one transaction, and a repeat finds the row.
- **Answer fields are named, not answered.** `submit_result` lists the field names
  the checker looks for, taken from `common/expected.json`. No expected value is
  in the code or prompts, and the agent never opens that file.
- **Tests use invented cases and a scripted model.** They check the machinery, not
  how well a real model does.

## Metamorphic testing

    python -m evals.metamorphic              # both systems; about 32 agent runs
    python -m evals.metamorphic baseline     # one system

`evals/metamorphic.py` changes one detail of an invented case (a date, a name, the document order, an
unofficial email, a removed approval, a newer notice) and checks that the result changes only as that
change requires. It uses no answer key and no model judge. The rules were written before any
real-model run. A held rule shows consistency, not correctness, so whether each unchanged case was
answered correctly is reported separately. Results: `results/metamorphic/<model>/results.csv`.
