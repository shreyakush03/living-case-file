# Task 3 plan: autonomous legal investigation

Written 23 December 2026, revised the same evening for eight workflows. Nothing in the code has changed. Approved 23 December.

## 1. What is already there

| Piece | What it does today | Gap |
| --- | --- | --- |
| `lcf/investigate.py` | Three strategies (single pass, iterative, challenged), report and objection formats, one reopen round | Hand-written loop, no LangGraph, no issue list or plan |
| Its `verify` step | Checks the quotation is in the named document and that the document was opened | Does not check that the passage supports the claim, its context, contradictions or source version |
| `evals/investigate_eval.py` | Runs strategies on R01 and R02 into a fresh folder each time | No evaluator, no scores, does not use Task 2 memory |
| App, Investigate tab | Run one question, highlighted proof, objections | No plan, trace, status or dashboard |

I found no saved research results on your laptop, so treat Task 3 as not yet measured.

## 2. What is missing

LangGraph graphs for four strategies, a plan and issue list, a full verifier, the investigation state, the Task 2 memory link, FastAPI, n8n and its eight workflows, the evaluator and benchmark, the dashboard, and the R03 new-evidence demonstration.

## 3. What we reuse

- Model client with rate limiting and retries (`lcf/llm.py`)
- Permission-checked tools (`lcf/tools.py`, `lcf/policy.py`)
- Judgments, both search profiles and the annotation units (`lcf/library.py`)
- Versioned records, trace and call counting (`lcf/store.py`)
- Case memory, staleness flags and forgetting (`lcf/memory.py`)
- Highlighted proof (`lcf/proof.py`)
- Document delivery used by the memory tests (`evals/memory_eval.deliver`)

## 4. How n8n and LangGraph work together

```mermaid
flowchart LR
  T[App, webhook, schedule] --> N[n8n] -- start, resume --> A[FastAPI] --> G[LangGraph]
  G -- saves every step --> C[(Checkpoints)]
  G -- events --> O[(Event outbox)] -- delivers --> N
```

| n8n owns | LangGraph owns |
| --- | --- |
| Triggers, schedules, waiting for people | Issues, plan, search, citations |
| Routing events to the next workflow | Verifying, challenging, revising |
| Retrying calls to the API, error alerts | Retrying the model, memory, deciding when to stop |

FastAPI sits between them and enforces permissions, approvals and duplicate checks in code.

**Both directions.** The graph writes an event, such as *finished*, *needs review*, *contradiction* or *paused*. FastAPI sends it to n8n. If n8n is off, the event stays in the outbox and a schedule collects it later.

### Subgraphs

```mermaid
flowchart TD
  m[Memory: load] --> i[Issues] --> p[Plan and prioritise] --> s[Select resources]
  s --> r[Retrieve and follow citations, one branch per issue in parallel] --> v[Verify]
  v --> c[Challenge] --> x[Contradictions and competing readings]
  x -- unresolved, budget left --> p
  x -- important and needs a person --> h[Pause for review] -- answer --> p
  x -- settled or budget used --> f[Memory: update] --> g[Report]
```

Each box is a reusable subgraph. Conditional edges choose the route, and a counter bounds every loop. A SQLite checkpoint after each step means a pause, crash or quota stop resumes where it was.

| Strategy | What it uses |
| --- | --- |
| 1. Retrieve, answer, verify | One retrieval, findings, verify |
| 2. Plan and execute | Issues, plan, each issue, combine, verify |
| 3. ReAct | The model picks the next action until it stops or the budget ends, then verify |
| 4. Investigator and challenger | Arjun investigates, Kavya searches on their own and objects, Arjun revisits, verify |

Kavya gets the question and Arjun's claims, not Arjun's search history. Each agent reads only what its own person may read.

### The verifier, the same for all four

1. Code checks: the document exists and the person may read it, version and text hash match, the quotation is at that place, it was opened.
2. One model judgement in a fresh context, with the surrounding text: does it support the claim, does context change it, does the claim go too far?
3. A search for contrary passages.

Result: supported, contradicted, unsupported or unresolved. If the evidence is too thin, the report says so and gives no conclusion.

### State

Each run has its own investigation ID, checkpoint thread and database, and starts from the same frozen copy of the case memory. Benchmark runs never write to real memory. Other runs keep old findings as history.

## 5. The eight workflows

| Workflow | Trigger | Action | Result | Main nodes |
| --- | --- | --- | --- | --- |
| 1. Research | Question from app or webhook | Validate, start, wait for the event | Findings returned | Webhook, IF, HTTP Request |
| 2. Ingestion | New document | Validate, skip duplicates, index, make searchable | Stored version | Webhook, IF, HTTP Request |
| 3. Re-investigation | Event: new evidence conflicts with a finding | Find affected claims, investigate only those | Revised findings, history kept | Switch, Execute Sub-workflow |
| 4. Citation check | Citation flagged | Open the original, verify | Verified, rejected or unresolved | Webhook, HTTP Request |
| 5. Memory upkeep | Daily schedule | Find findings resting on replaced or contradicted sources, using no model calls | Flags, which start workflow 3 | Schedule Trigger, IF |
| 6. Human review | Event: needs review | List it for the lawyer, wait, resume from the checkpoint | Investigation continues | Wait, Webhook |
| 7. Benchmark | Manual start | 16 runs one at a time, score, collect | Comparison tables | Loop, Execute Sub-workflow |
| 8. Failures | Error, or event: paused | Record, retry a limited number of times, resume after the quota resets | Resumed or reported failed | Error Trigger, Switch, Wait |

One shared sub-workflow calls the API with retries. A request key stops duplicate jobs, and a follow-up run can't start another follow-up.

**Review and notices.** A pending review shows in the Streamlit app. Email or chat alerts would need your account, so I leave them out unless you want one. The app has no login yet, so it can't prove who answered. The answer is saved as that person's statement, not as verified evidence.

## 6. New files and dependencies

```
lcf/investigation/   state.py, nodes.py, graphs.py, verifier.py, retrieval.py
api/                 main.py, schemas.py, jobs.py, events.py
n8n/                 docker-compose.yml, 8 workflows and 1 shared sub-workflow (JSON)
evals/               research_evaluator.py, research_benchmark.py
docs/                TASK3_ARCHITECTURE.md, TASK3_SETUP.md
tests/               test_investigation.py, test_api.py, test_evaluator.py
```

New packages: `fastapi`, `langgraph-checkpoint-sqlite`, plus `uvicorn` and `httpx` listed explicitly. Also Docker Desktop with the n8n image. `sentence-transformers` only if we add meaning search.

**No PostgreSQL.** SQLite already holds our records and can hold the checkpoints, so a second database adds setup without a benefit on one laptop. Docker Compose runs n8n only; the API runs in your existing Python environment.

`lcf/investigate.py` and the current tab stay until the new version passes its tests.

## 7. Technical problems to expect

- **Quota.** I estimate 250 to 400 Gemini requests for the 16 runs with verification, out of 500 a day. The benchmark resumes where it stopped. Repeats would need a second day, so I would repeat only strategies 1 and 4.
- **Small answer key.** The reference file has 3 checked claims per question. Percentages from that are weak evidence. I read only its field names, not its contents.
- **Judging support is a model's opinion.** We check a sample by hand and report it.
- **Meaning search** needs the BGE-M3 model the indexes were built with, a download of a couple of gigabytes. I plan keyword search on both profiles and will say so.
- **Docker on your laptop** is unconfirmed.
- **n8n 2.x changes:** workflows must be published, and nodes can't read environment variables by default, so the API token goes in an n8n credential.
- **Local security:** the API and n8n listen only on your own computer, with a token. I still have to test that n8n in Docker can reach the API that way.
- **One run each** can't show which strategy is reliably better.
- **Scope.** This is a large build. The assignment does not ask for n8n or FastAPI. Tasks 4 and 5, your handwritten report and the video are still due on 28 December.

## 8. Order of work

| Phase | What | How you test it |
| --- | --- | --- |
| 1 | Inspect (done) | This document |
| 2 | State, retrieval, verifier, checkpoints | Unit tests, check one citation |
| 3 | Subgraphs and four strategies | Each strategy on R01, stop and resume one |
| 4 | FastAPI and events | Start and resume a run |
| 5 | Workflows 1 and 8 | Import, run, force a failure |
| 6 | Evaluator, benchmark, workflow 7 | One run scored, then all 16 |
| 7 | Workflows 2, 3, 6 | R03 new evidence and a review |
| 8 | Workflows 4, 5, Streamlit, full tests | Results files |

I test each phase before the next and explain it. The assignment's comparison comes early, so if time runs short it is workflows 4 and 5 that are at risk.

## One choice for you

To measure false acceptance and rejection, the verifier has to judge the reference claims. **My suggestion:** do it after a run has finished, in a separate evaluator process that writes only scores. The investigating agents never see the claims or the scores. The other way, counting only reference claims a strategy happens to make, would leave very few to count.
