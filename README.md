# Living Case File

An agent for a law firm that keeps every fact and action tied to its source.

**Status:** the single agent and the team patterns (Task 1) and the memory strategies (Task 2)
are built. New here? Read `docs/BEGINNER_GUIDE.pdf`.
`docs/FINDINGS.md` says what has been measured with a real model and what has not.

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
| root | The app (`app.py`), the two checker adapters (`baseline.py`, `orchestrate.py`), `check_model.py` and setup files |
| `lcf/` | The agents, orchestration, permissions, state and search |
| `evals/` | Experiments and comparisons, run from the root as `python -m evals.NAME` |
| `tests/` | Machinery tests with a scripted model |
| `docs/` | Plan, findings, brief review, and the assignment sheet in `docs/assignment/` |
| `prompts/`, `stress/` | Inputs for the Task 5 experiments |
| `results/` | Run outputs |

## Set up

Python 3.10 or newer. In this folder, on Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Put your Gemini key in `.env`. To use a free model on your own computer instead, install Ollama and run `python free_model.py local`. `python free_model.py gemini` goes back.
Meaning-based search is optional: `pip install sentence-transformers`.

## Run

```powershell
python -m unittest discover tests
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
