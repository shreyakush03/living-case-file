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

## Phase 6: the scorer and the benchmark

| File | Job |
| --- | --- |
| `evals/research_evaluator.py` | The only Task 3 code that opens the reference evidence. Defines and calculates every measure |
| `evals/research_benchmark.py` | Runs 4 strategies x R01, R02 x 2 retrieval profiles, scores each, writes the tables |
| `n8n/workflows/7_benchmark.json` | Runs the same 16 from n8n, one at a time, and shows the table |

Ideas to be able to explain:

- **The agents never see the answers.** Scoring starts after a run has ended, in a separate model
  call. The API returns numbers only. A test checks that the investigation code never names the file.
- **Two different tests of false acceptance.** Per strategy: does its final output assert a
  reference claim that is labelled unsupported? For the verifier: given each reference claim and its
  passage, does it accept it? All strategies share the verifier, so that is measured once per
  question and profile.
- **Fair comparison:** same model, budget, starting case file and passages to search. Each run has
  its own folder and saves no memory.
- **Stops:** a pause (quota or network) ends the loop and the next start continues from the
  checkpoint. A failed run is listed and the others go ahead.
- **Orchestration time** is the time n8n saw minus the engine's own time. n8n asks every 15
  seconds, so most of it is waiting to ask.

Limits: the reference has 3 checked claims per question, one run per configuration is not a
reliability test, and the scorer uses the same model as the agents, so check some scores by hand.
Latency includes waiting for the free tier's requests-per-minute limit.

Run it (it stops at the daily quota and carries on when run again):

    .\.venv\Scripts\python.exe -X utf8 -m evals.research_benchmark

For n8n, run `n8n\setup.py` again to import the new workflow, then open *LCF 7: benchmark* and
press *Execute workflow*. Use one or the other at a time, not both.

## Phase 7: new evidence, re-investigation and human review

| File | Job |
| --- | --- |
| `lcf/investigation/living.py` | The lasting matter file: takes in documents, finds affected findings, records what changed |
| `n8n/workflows/2_new_evidence.json` | Documents arrive at `/webhook/evidence`; checks the request and stores them |
| `n8n/workflows/3_recheck.json` | Starts the recheck when workflow 8 passes on an *evidence stored* event |
| `n8n/workflows/6_human_review.json` | Publishes a form, waits up to 3 days, resumes the investigation |

How new evidence travels:

1. The engine checks the sender's permission, skips a document whose text is already stored, and
   saves a changed one as a new version. Clients can send only client kinds of document.
2. It sends an event holding IDs only. Workflow 8 passes it to workflow 3.
3. Affected findings are found in two ways. Code marks every finding that quotes a replaced
   version. The model may add others, but only with a quotation that is in the new document.
4. The investigator and challenger recheck those findings only. Each becomes *upheld*, *revised*,
   *withdrawn* or *unresolved*. Without a claim that passed the check, it can't be upheld or revised.
5. The earlier wording stays in the finding's history.

Ideas to be able to explain:

- **Only runs started with `"remember": true` save findings.** The benchmark never does, so runs
  can't affect each other.
- **No endless loops.** One recheck per batch of evidence, and a recheck can't start another.
- **A lawyer's answer is recorded as what that person said, not as proof.**
- **Contradictions left at the end are recorded as events, not rerun**, to protect the quota.

Limits: the review form trusts the ID typed into it, so it is safe only on this computer. It was
tested with a scripted model, not yet with Gemini.

### Try it

Restart the API, run `n8n\setup.py` again, then in the same PowerShell window:

    $token = (Select-String -Path .env -Pattern '^LCF_API_TOKEN=(.+)$').Matches[0].Groups[1].Value
    $h = @{ 'X-API-Token' = $token }
    # 1. an investigation whose findings are kept
    Invoke-RestMethod -Method Post http://127.0.0.1:5678/webhook/research -Headers $h -ContentType 'application/json' -Body '{"actor_id":"arjun","question_id":"R01","strategy":"challenger","remember":true}' | ConvertTo-Json -Depth 5
    # 2. Horizon's corrected response and the meeting notes arrive (R03)
    Invoke-RestMethod -Method Post http://127.0.0.1:5678/webhook/evidence -Headers $h -ContentType 'application/json' -Body '{"actor_id":"arjun","matter":"A","story_documents":["matter-a-response:v2","matter-a-meeting:v2"],"question_id":"R03"}' | ConvertTo-Json -Depth 5
    # 3. after a few minutes: the findings and their history
    Invoke-RestMethod "http://127.0.0.1:8000/matters/A/findings?actor_id=arjun" -Headers $h | ConvertTo-Json -Depth 6

## Phase 8: citation check, memory upkeep and the screens

| File | Job |
| --- | --- |
| `n8n/workflows/4_check_citation.json` | A citation arrives at `/webhook/citation`; returns verified, rejected or unresolved |
| `n8n/workflows/5_memory_upkeep.json` | Every day at 14:00: finds saved findings that went out of date |
| `ui/client.py` | How the app calls n8n and the engine, on this computer only |
| `ui/research.py` | The *Autonomous investigation* and *Benchmark* screens |

Ideas to be able to explain:

- **Workflow 4 uses the same check as the four strategies.** An invented quotation is rejected by
  code, without a model call.
- **Workflow 5 uses no model calls.** Code compares each finding's source with the newest version.
  For anything out of date it sends the same event as new evidence, so workflow 3 rechecks it. A
  finding already rechecked against that version is left alone.
- **The app starts a run through n8n** if n8n is running, and otherwise asks the engine directly. Both
  use the same request key, so there can never be two runs.
- **The app shows saved state only.** The issues, plan and evidence come from the last LangGraph
  checkpoint, so they appear while the run is still going.
- **What counts against a run's budget:** answered requests. A request Google refused does not, and
  a run whose budget ends still writes its report.

### Try it

Restart the API and run `n8n\setup.py` again, then start the app and open *Autonomous investigation*:

    .\.venv\Scripts\python.exe -m streamlit run app.py

Check one citation (one Gemini request):

    $token = (Select-String -Path .env -Pattern '^LCF_API_TOKEN=(.+)$').Matches[0].Groups[1].Value
    $body = @{ actor_id = "arjun"; document_id = "sc-efbf193a24e75f12"; claim = "A no-dues certificate alone does not defeat a genuine claim."; quote = "Merely because the contractor has issued No Due Certificate, if there is acceptable claim, the court cannot reject the same" } | ConvertTo-Json
    Invoke-RestMethod -Method Post http://127.0.0.1:5678/webhook/citation -Headers @{ 'X-API-Token' = $token } -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 5

## How it handles any question ("auto")

Until 24 December a person had to choose the strategy, so "how many people are working on this
case?" went through a full certificate investigation. Now the investigator decides, in this order:

1. **Triage** (one model call). It reads the question and the matter documents and picks a route.
2. **Record:** the documents already state the answer. It gives the answer with a quotation, and the
   usual claim check tests it. If the check fails, the answer is dropped and it researches instead.
3. **Research:** the ReAct graph, for questions that need judgments.
4. **Contested:** the investigator and challenger graph, for disputed points.
5. **Outside:** it says it has no material for the question and gives no answer.

The four strategies in the comparison are unchanged, and "auto" is not one of them. A person can
still choose a strategy by hand. A run can be ended with **Stop**
(`POST /investigations/{id}/stop`).

In the research route each step sees what was already done and what is still unknown, and can
search, follow a citation, read another part of a judgment or open a matter document. Details and
limits are under "Audit of the investigation engine" in `FINDINGS.md`.
