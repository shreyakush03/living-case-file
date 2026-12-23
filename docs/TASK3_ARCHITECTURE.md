# Task 3: how it is built

Written phase by phase. Plan: [TASK3_PLAN.md](TASK3_PLAN.md).

## Phase 2: the shared foundations

Every strategy stands on these four pieces, which is what makes the later comparison fair.

| File | Purpose | The idea to explain |
| --- | --- | --- |
| `lcf/investigation/state.py` | What one investigation knows | Plain data, so it can be saved. Each run works on a copy of the database |
| `lcf/investigation/evidence.py` | One format for passages, search, following citations | A passage keeps its source, version, place and hash |
| `lcf/investigation/verifier.py` | The claim check | Code checks first, then one model judgement |
| `lcf/investigation/checkpoints.py` | Saved progress | LangGraph stores the state after each step under the investigation ID |

### The claim check, in order

1. Does the source exist, and may this person read it? (code)
2. Is it the right version, with unchanged text? (code)
3. Is the quotation really there? (code)
4. Did the investigator open that passage? (code)
5. Search for other passages, then ask the model once, in a fresh context: does it support
   the claim, does context change it, does the claim go too far, does another passage conflict?

A failed code check never reaches the model. A contrary quotation counts only if code finds
those words in a passage the model was shown.

| Result | When |
| --- | --- |
| supported | All checks pass and nothing conflicts |
| contradicted | The passage, or another one, cannot be true together with the claim |
| unsupported | A code check fails, the passage does not support it, or the claim goes too far |
| unresolved | Only partly supported, context limits it, the version was replaced, or the model could not be asked |

### Following citations

Patterns read law report citations (SCC, AIR, SCR) from a passage, plus those the saved
citation annotation places there. A citation matching a judgment in the library can be
opened. The others are listed as unavailable, so nothing is assumed about them.

### Limits of this phase

- The support judgement is one model's opinion. It is checked by hand later.
- Citations written in other styles, or cases named without a citation, are not followed.
- Search is by keyword.

### Try it

    python -m unittest tests.test_investigation
    python -m evals.check_citation --offered R01

## Phase 3: subgraphs and the four strategies

| File | Purpose |
| --- | --- |
| `lcf/investigation/nodes.py` | The steps: issues, plan, search, findings, check, challenge, report |
| `lcf/investigation/graphs.py` | Joins the steps into subgraphs and the four strategies |
| `evals/research_run.py` | Runs one strategy on one research question |

```mermaid
flowchart TD
  L[Load matter context] --> S{Strategy}
  S -->|retrieve, verify| R1[One search] --> F[Findings]
  S -->|plan and execute| P[Issues and plan] --> Q[Searches in parallel] --> I[Findings per issue]
  S -->|react| A[Choose next action] --> A
  A --> F
  S -->|challenger| P2[Issues and plan] --> Q2[Searches in parallel] --> F2[Arjun's findings]
  I --> V[Check each claim]
  F --> V
  F2 --> V2[Check each claim] --> K[Kavya searches and objects]
  V --> D{Problem and budget left?}
  K --> D
  D -->|yes| O[Reopen with new searches]
  D -->|important, needs a person| H[Pause and ask a lawyer]
  D -->|no| W[Report from supported claims only] --> M[Update memory, if asked]
```

`O` returns to the searches (or, for react, to choosing actions), then to the findings and the check.

Ideas to be able to explain:

- **The model gives structured answers; code runs the loop.** Searches, checks, budgets and the
  decision to stop are ordinary code.
- **Subgraphs:** planning, research, checking and challenge are each a small graph used as one step.
- **Parallel:** each planned search is its own branch.
- **Cycles with limits:** at most 2 rounds of re-investigation, 30 model requests, 20 searches.
- **Checkpoints:** state is saved after each step, and after each claim checked, so a quota stop
  resumes without repeating work.
- **Interrupt:** the graph can pause on a contradiction and continue with a lawyer's answer. The
  answer is kept as a statement, not as proof.
- **No forced answer:** with no supported claim, the report says the evidence establishes none.
- **Independence:** Kavya plans her own searches and reads with her own permissions.

Limits: "parallel" branches take turns on the local database. Memory is only written when asked,
so benchmark runs leave it unchanged.

### Try it

    python -m unittest tests.test_graphs
    python -m evals.research_run challenger R01

## Phase 4: the API and events

| File | Purpose |
| --- | --- |
| `api/main.py` | The endpoints, the token check and the single worker that runs investigations |
| `api/schemas.py` | What a request may contain |
| `api/jobs.py` | Job status and the event outbox, in SQLite |
| `lcf/investigation/runner.py` | Sets up one isolated run; used by the API and the command line |

| Request | What it does |
| --- | --- |
| `POST /investigations` | Start one. Returns its ID at once |
| `GET /investigations/{id}` | Status and progress |
| `GET /investigations/{id}/result` and `/trace` | Findings, and how they were reached |
| `POST /investigations/{id}/resume` | Carry on after a quota stop, or answer a review question |
| `GET /events`, `POST /events/{id}/ack` | Events not yet delivered to n8n |

Ideas to be able to explain:

- **Why an API:** n8n can't call Python functions. One door also means one place for checks.
- **Long runs:** the request returns an ID, and the caller asks for status later.
- **Duplicates:** the same `request_key` never starts a second run.
- **Outbox:** an event is saved before it is sent, so nothing is lost if n8n is off. Events carry
  IDs and a status, never case text.
- **Restart:** a run cut off by a restart is marked paused and can be resumed from its checkpoint.
- **Access:** only the same matter, with at least the same visibility, can read a result. The
  challenger never reads more than the person who asked.

Limits: the token identifies the calling program, not the lawyer, because the app has no login.
Runs are one at a time. Document upload, re-investigation and benchmark requests arrive with
their workflows.

### Try it

Add a token once:

    Add-Content .env "`nLCF_API_TOKEN=$([guid]::NewGuid().ToString('N'))"

Start the API, then open http://127.0.0.1:8000/docs:

    .\.venv\Scripts\python.exe -X utf8 -m uvicorn api.main:app --host 127.0.0.1 --port 8000

## Phase 5: the first n8n workflows

| File in `n8n/` | Trigger | Action | Result |
| --- | --- | --- | --- |
| `workflows/0_call_the_api.json` | Another workflow | Call the API with the token, 3 tries | Status code and body |
| `workflows/1_research.json` | `POST /webhook/research` | Check the input, start, ask for status every 10 s | The checked findings |
| `workflows/8_events_and_failures.json` | An event from the API, or every 5 minutes | Acknowledge, then retry paused runs | Resumed or recorded |
| `workflows/9_error_handler.json` | Another workflow fails | Note which step and why | A record in n8n |
| `docker-compose.yml`, `setup.py` | You run `setup.py` | Start n8n, save the token, import, publish | Ready to use |

Ideas to be able to explain:

- **n8n holds no reasoning.** It validates, calls, waits and routes.
- **Sub-workflow:** every API call goes through one place.
- **Two ways to get events:** the API pushes them, and a schedule collects any that were missed.
- **Bounded:** 60 status checks, 3 retries (after 3 minutes, 30 minutes, then the quota reset).
  The API also refuses more than 5 resumes.
- **No repeats:** the event is acknowledged first, and only one resume can claim a paused run.
- **Secrets:** the token is an n8n credential, so the workflow files contain none.

Tested against a real n8n 2.49.9 in Linux with a stand-in model: a research request end to end,
a refused input, a forced quota stop that resumed after 3 minutes, an event collected by the
schedule, and the API being off. Not yet tested on Docker Desktop for Windows or with Gemini.

### Try it

Start the API in one window, then in another:

    .\.venv\Scripts\python.exe -X utf8 n8n\setup.py

Restart the API, then open http://127.0.0.1:5678 to see the workflows. Ask a question
(this uses Gemini requests):

    $token = (Select-String -Path .env -Pattern '^LCF_API_TOKEN=(.+)$').Matches[0].Groups[1].Value
    Invoke-RestMethod -Method Post http://127.0.0.1:5678/webhook/research -Headers @{ 'X-API-Token' = $token } -ContentType 'application/json' -Body '{"actor_id":"arjun","question_id":"R02","strategy":"retrieve_verify"}' | ConvertTo-Json -Depth 5
