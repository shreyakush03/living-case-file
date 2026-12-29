# Living Case File

An agent for a law firm that keeps every fact and action tied to its source.

**Status (28 December 2026):** all five tasks are built and measured. The app and all new work use NVIDIA's
`nvidia/nemotron-3.5-super-vl-120b-a12b`. `docs/FINDINGS.md` says what was measured and `docs/REPORT_EVIDENCE.md` lists
the numbers and files for each report question. New here? Read `docs/guide/BEGINNER_GUIDE.md`.

**Which model produced which results.** Scores from different models are not comparable.

| Task | NVIDIA | Other models |
| --- | --- | --- |
| 1 | Adaptive plan, single, sequential and parallel, on three requests | All seven older approaches, on `gemini-3.5-flash-lite` |
| 2 | Five memory strategies, forgetting and lesson transfer | Five memory strategies on `gemini-3.5-flash-lite`; one also on `gemini-3.1-flash-lite` |
| 3 | Full comparison, 16 of 16 runs, with longer time limits; the recheck after new evidence did not finish | Full comparison on `qwen3.5:9b` (Kaggle) |
| 4 | Reactive, proactive and adaptive on both cases, two trials; three of the 12 runs stopped early | Full comparison on `qwen3.5:9b` (Kaggle); noisy week also on `gemini-3.5-flash-lite` |
| 5 | Every part, plus the improved version | Every part except the improved version, on `gemini-3.5-flash-lite` |

Most results are one run each. On NVIDIA, three Task 4 story runs (proactive twice, reactive once) stopped at the second request; on
`qwen3.5:9b`, the adaptive story run stopped before its last one.

## Frameworks

LangChain (`create_agent`) runs the single agent, the planner and the final writer
(`lcf/langchain_agent.py`). CrewAI runs the specialist agents (`lcf/crew.py`). Model calls go
through our own client and every tool call through `lcf/tools.py`, so permissions, call limits
and the trace do not depend on either framework. CrewAI telemetry and trace upload are off.
Install with `pip install -r requirements.txt` on Python 3.10 to 3.13, ideally in `.venv`.

## Ways of organising the agents (Task 1)

`single`, `sequential`, `parallel`, `router`, `evaluator`, `hierarchical` and `orchestrator`, all in
`lcf/orchestrate.py` (the flow runs as a LangGraph graph), with the agents and their tools in `lcf/agents.py`. Choose one on the Ask
tab, or compare them: `python -m evals.patterns_eval` (see `docs/plans/TASK1_PLAN.md`). Every run is added to
`results/patterns/history.csv`; `--again` repeats a saved run. `--rescore` applies the checks again to saved runs without model calls.

### The Casebook and the adaptive plan

The app opens on the Casebook: ask a question on the matter, and the plan is drawn beside the answer as it is made and
carried out. `lcf/dynamic.py` (`dynamic`) has no fixed team. It lists what is available, makes only the tasks the request
needs, gives each its own resources with a reason, and plans again when a paper arrives, a resource is lost or time gets
short. Code looks for every quotation in its source, and marks which findings stand, which no longer hold and which need
another look. Whether the words prove the finding is for the lawyer to judge. The brief and the plan are saved for Task 2.
**Something has changed** adds the next supplied papers, a client message, an outage or a shorter deadline.
The older screens are under **All tools**. Measured against three other ways of working on NVIDIA:
`docs/REPORT_EVIDENCE.md`, Q1. To repeat it:
`python -m evals.patterns_eval --folder=patterns_nvidia --only brief dynamic single sequential parallel --again`.

## Memory and learning (Task 2)

Five strategies in `lcf/memory.py`: `casefile` (ours), `recent`, `full`, `search` and `summary`.
`lcf/loop.py` recalls, works, records and learns as a LangGraph graph. SQLite holds the records.
`lcf/vectors.py` finds similar passages with LanceDB and FastEmbed on this computer; the model
(about 70 MB) is downloaded on first use. See `docs/plans/TASK2_PLAN.md`.

```powershell
python -m evals.memory_eval casefile recent        # start with these two
python -m evals.memory_eval                        # all five; finished requests are kept
python -m evals.memory_eval forget                 # delete a fact, check it stays deleted
python -m evals.memory_eval transfer               # lessons on an unfamiliar matter B request
$env:LCF_MODEL="another-model"; python -m evals.memory_eval casefile   # second model
```

Results go to `results/task2/`: `summary.csv`, `requests.csv`, and each answer with its context.

**Result on NVIDIA** (six requests, one run each): full history gave 25 of 25 answer points and the case file 24 of 25,
using about a fifth of the memory text (7,322 characters against 36,567). Running summary gave 20, search 17 and recent
messages 16. Nothing private leaked. Full history carried outdated details nine times and the case file never did.

## Folders

| Folder | What is in it |
| --- | --- |
| root | The app (`app.py`), the checker adapters (`baseline.py`, `proposed.py`, `improved.py`, `orchestrate.py`), `check_model.py` and setup files |
| `lcf/` | The agents, orchestration, permissions, state and search |
| `evals/` | Experiments and comparisons, run from the root as `python -m evals.NAME` |
| `tests/` | Machinery tests with a scripted model |
| `docs/` | Findings, report evidence, experiments, decisions and runbook; `plans/`, `results/` (reviews and earlier runs), `guide/` for beginners and `assignment/` |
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

**3. Add your key.** Put your NVIDIA key (from build.nvidia.com) in `.env` as `NVIDIA_API_KEY`, then run
`python free_model.py nvidia`. For the Autonomous investigation tab, also set `LCF_API_TOKEN` to any 16 or
more characters. To use a free model on your own computer instead, install Ollama and run
`python free_model.py local`.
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

**Result on NVIDIA** (four runs per strategy): the four strategies found 7 to 9 of 12 required findings, too close to name
a winner. The three longer ones used 3 to 4 times the tokens of a single search, and more of their claims were supported
(83 to 96% against 75%). These runs needed longer limits (`docs/RUNBOOK.md`). Details: `docs/REPORT_EVIDENCE.md`, Q5 and Q6.

In the app, the **Autonomous Investigation** section runs a question and shows the trace. It and
n8n call the same API, which needs `LCF_API_TOKEN` (16 characters or more) in `.env`:

    python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
    python n8n/setup.py          # needs Docker Desktop: starts n8n and imports the workflows
    streamlit run app.py

Restart the API after `setup.py`. n8n is at http://127.0.0.1:5678. See
`docs/plans/TASK3_ARCHITECTURE.md` for each part and each workflow.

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

**Result on NVIDIA** (two trials): on the noisy week, proactive and adaptive found both needed changes in time in both
trials, and reactive found neither until someone asked. On the story, adaptive finished both times, with 2 of 3 changes
found in time and 4 of 5 suggestions unnecessary; proactive stopped early both times. Adaptive did not reliably cost less. Details: `docs/REPORT_EVIDENCE.md`, Q7.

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
- **Labels:** before trusting the evaluator scores, check `labels.csv` in the model's folder, correct any
  wrong one, and run `evaluators` again (saved judgements are reused). Everything for Task 5 is kept in a folder
  per model under `results/task5/`.

**Result on NVIDIA:** baseline 9 of 12 common cases, proposed 8, improved 8. `improved.py` adds checks on the form of
a result. It passed C12 in all three repeats, where the other two failed all three, and 3 of 4 stress cases against
2 for the proposed system. The optimiser rolled back every rule it tried, so the automatic prompt is the same as the
original. The checker's scores include cases failed only over a field name; see `docs/FINDINGS.md`.

**Earlier result on `gemini-3.5-flash-lite`:** baseline 7 of 12, proposed 8 of 12. The lead changed sides between the
models, so neither result shows that one of these two systems is better.

## Models, tokens and cost

The model in use is `nvidia/nemotron-3.5-super-vl-120b-a12b` (free trial, no temperature set, held to 9 requests a
minute). Task 5's judge is `qwen/qwen4-35b-a3b`, set with `LCF_JUDGE_MODEL`; without it the NVIDIA model would mark
its own work. `LCF_NVIDIA_PATIENCE` sets how many seconds to wait for one reply (120 unless set). `python free_model.py nvidia|local|groq|gemini` changes the model. With no `.env` at all, the code
falls back to `gemini-3.5-flash-lite`. Results for different models are not mixed. Every run records its model, calls and tokens. `estimated_usd` in `results/results.csv`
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

![System architecture: app and engine, agents and investigation, code checks at the trust boundary, database and court library](docs/architecture.png)

| File | Job |
| --- | --- |
| `lcf/policy.py` | Who may read what; which source outranks which |
| `lcf/store.py` | Saved state, history, approvals and the ledger of actions |
| `lcf/tools.py` | The only door between the model and the case file |
| `lcf/agent.py` | The single-agent loop and its instructions |
| `lcf/llm.py` | The model services (NVIDIA, Ollama, Groq, Gemini), with counted retries |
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
