# Living Case File: a beginner's guide

A tour of the project for someone seeing it for the first time. No programming knowledge is needed.

## 1. What is it?

Living Case File is a small website that helps a law firm work on a case with AI helpers. You type a request. The helpers read the case documents, look up court judgments and write an answer that names its sources. Each person sees only what their job allows.

**The example case.** Aster Components says Horizon has not paid it in full. Horizon disagrees. The team must work out what happened, what is proven and what is still missing. This is the practice case supplied with the assignment.

| Person | Job | Can see |
|---|---|---|
| Nisha | Lead lawyer. Approves actions | Everything in matter A, including private lawyer notes |
| Arjun | Researcher | Shared and team documents |
| Kavya | Review lawyer | Everything in matter A |
| Dev | Case coordinator | Shared and team documents |
| Meera | The client, Aster | Only what is shared with the client |
| Farah | Lawyer on another case (matter B) | Nothing from matter A |

## 2. Five words to know

| Word | Meaning |
|---|---|
| Matter | One legal case |
| Model | The AI that reads and writes text. This project uses a free NVIDIA-hosted model, Nemotron 3.5 Super |
| Agent | The model given one job and a few tools, such as "read the documents" |
| Orchestration | The order in which agents work and pass results to each other |
| Memory | What is kept from earlier requests so that work is not repeated |

## 3. How to open it

In the `living-case-file` folder, in Windows PowerShell:

```
.\.venv\Scripts\python.exe -X utf8 -m streamlit run app.py
```

A page opens in your browser. Press Ctrl+C in PowerShell to stop it.

<div class="page"></div>

## 4. How the website works

```mermaid
flowchart TB
  A[Pick who you are] --> B[Type a request]
  B --> C[Choose how agents work<br>and which memory to use]
  C --> D[Press Run]
  D --> E{Permission check<br>in ordinary code}
  E --> F[Recall useful earlier work]
  F --> G[Agents read documents<br>and judgments]
  G --> H[One answer with its sources]
  H --> I[Save what was done<br>and any lesson]
  I -.next request.-> F
```

The permission check is not left to the AI. Ordinary code decides what each person and agent may open, so asking nicely cannot get round it.

| Tab | What you do there |
|---|---|
| Ask | Type a request and read the answer |
| Investigate | Test one legal question, with a second agent arguing the other side |
| Story runs | See the case played out over several days |
| Documents | Read the case documents you are allowed to see |
| Workspace | See saved facts, tasks, lessons and actions waiting for approval |
| Court library | Search 230 court judgments |

<div class="page"></div>

## 5. The screens

**Ask.** Choose a person on the left, type a request (or press the button for Nisha's), pick a pattern and a memory, then press Run.

![Ask screen](guide_images/ask.png)

**The same screen for the client, Meera.** Meera can read only shared material, cannot approve actions and cannot reset the case.

![Meera's view](guide_images/meera.png)

**Who can do what** (a box on the Ask tab) lists every person and the agents that can work for them.

![Who can do what](guide_images/who.png)

**Documents.** The files you may read. The button brings in a corrected reply from Horizon, to show how the app reacts to a change.

![Documents](guide_images/docs.png)

**Workspace.** Anything that rests on an outdated document appears under "Needs rechecking". Here you can also delete or forget a fact.

![Workspace](guide_images/work.png)

<div class="page"></div>

## 6. Task 1: preparing the case with a team of agents

Nisha asks: "Prepare this matter for review." Instead of one AI doing everything, the work is split.

| Agent | Its one job |
|---|---|
| Document analyst | Reads the case files and compares both sides' accounts |
| Records clerk | Checks saved facts, tasks and approvals |
| Legal researcher | Finds and opens court judgments |
| Client coordinator | Works out what to ask the client. Sees only client-safe material |
| Action officer | Prepares reminders and messages. Applies only what is approved |
| Reviewer | Checks findings against the sources |
| Drafter | Writes a full draft and improves it |

Agents do not chat with each other. Each writes a short report, and the next one receives the reports it needs.

### The four patterns we compare

**Single agent.** One agent does everything. This is the baseline.

```mermaid
flowchart LR
  R[Request] --> S[One agent with all tools] --> A[Answer]
```

**Sequential.** One after another, like an assembly line.

```mermaid
flowchart LR
  R[Request] --> D[Document<br>analyst] --> C[Records<br>clerk] --> L[Legal<br>researcher] --> V[Reviewer] --> A[Answer]
```

**Parallel.** Several work at the same time.

```mermaid
flowchart LR
  R[Request] --> D[Document analyst] --> W[Writer]
  R --> C[Records clerk] --> W
  R --> L[Legal researcher] --> W
  R --> Q[Client coordinator] --> W
  W --> A[Answer]
```

**Adaptive plan** (our system, used on the Casebook screen). It has no fixed team. It makes only the tasks this request needs, runs independent ones side by side, and plans again when something changes.

**Orchestrator and workers.** A coordinator reads each report and decides who works next. It also changes its plan when a new document arrives.

```mermaid
flowchart LR
  R[Request] --> O{Orchestrator}
  O -->|task| W[Chosen agents]
  W -->|report| O
  N[New document] -.-> O
  O -->|enough| A[Answer]
```

The app also has three extra patterns: **router** (picks only the agents this kind of request needs), **evaluator and optimizer** (draft, review, revise) and **hierarchical** (a manager, team leads and their agents).

### What we measured on NVIDIA

One run each, so treat small differences with care. "Calls" are requests sent to the model, so fewer is cheaper.

| Approach | Short question: calls | Full brief: calls | Full brief: basic checks | New evidence: basic checks |
|---|---|---|---|---|
| Adaptive plan (ours) | 3 | 9 | 7 of 7 | 7 of 7 |
| Single | 3 | 5 | 7 of 7 | 5 of 7 |
| Sequential | 9 | 13 | 7 of 7 | 6 of 7 |
| Parallel | 13 | 17 | 6 of 7 | 6 of 7 |

The adaptive plan did best when new evidence arrived, but it was the slowest on the brief: 324 seconds against 102 for the single agent. It was improved after its first results were read, so it had a second try.

### An earlier test on another model (gemini-3.5-flash-lite)

| Approach | Short question: calls | Full brief: calls | Full brief: basic checks | Full brief: harder checks |
|---|---|---|---|---|
| Single | 4 | 4 | 7 of 7 | 3 of 6 |
| Sequential | 9 | 15 | 7 of 7 | 1 of 6 |
| Parallel | 15 | 14 | 7 of 7 | 1 of 6 |
| Orchestrator | 11 | 21 | 7 of 7 | 1 of 6 |

In this test the single agent was cheapest and did best, but its lead on the harder checks did not repeat in two more runs. All four briefs missed that the signed certificate is not on file, and that two dates clash. The harder checks were written after reading the answers.

<div class="page"></div>

## 7. Task 2: memory and learning from mistakes

A case runs for weeks. The app should remember useful work, drop what turned out wrong and never show private material to the wrong person.

```mermaid
flowchart LR
  A[New request] --> B[Recall<br>only what this person may see]
  B --> C[Do the work]
  C --> D[Record what happened]
  D --> E[Learn a short rule<br>from any mistake]
  E -.used next time.-> B
```

A lesson looks like "If a document is not found, list the documents first". The agent that writes lessons never sees case text, so a lesson cannot carry one client's facts to another.

### Five ways of remembering that we compare

| Strategy | What the agent is given | Like |
|---|---|---|
| Recent history | The last two exchanges | Short-term memory |
| Full history | Everything so far | Rereading the whole file |
| Search past work | Only the passages closest to the question | Using an index |
| Running summary | A summary that is rewritten after each request | Handover notes |
| Case file (ours) | Facts with their sources, warnings on outdated ones, lessons | A well-kept case file |

### When a fact changes

Horizon first says it paid on 28 March, then corrects this to 30 March.

```mermaid
flowchart LR
  V1[Reply v1<br>28 March] -->|corrected by| V2[Reply v2<br>30 March]
  V2 --> F[Saved facts that used v1<br>are marked Recheck]
  V2 --> K[Unrelated facts<br>stay as they are]
```

A lawyer can also make the app **forget** something. It is removed from saved facts, earlier answers and summaries, and an agent cannot save it again. The record of what was done is kept for audit.

### What we measured on NVIDIA

Six requests from the story, one run each, so treat small differences with care.

| Strategy | Answer points | Answer points without the first request | Earlier facts recalled | Memory text given (characters) |
|---|---|---|---|---|
| Full history | 25 of 25 | 19 of 19 | 12 of 12 | 36,567 |
| Case file (ours) | 24 of 25 | 19 of 19 | 11 of 12 | 7,322 |
| Running summary | 20 of 25 | 18 of 19 | 7 of 12 | 5,351 |
| Search past work | 17 of 25 | 13 of 19 | 5 of 12 | 5,790 |
| Recent history | 16 of 25 | 16 of 19 | 5 of 12 | 3,966 |

At the first request nothing has been remembered yet, so differences there are chance. Full history came first by a little. The case file came close with about a fifth of the text, and full history also carried outdated details 9 times.

### An earlier test on another model (gemini-3.5-flash-lite)

| Strategy | Answer points | Earlier facts recalled | Model calls |
|---|---|---|---|
| Running summary | 24 of 25 | 8 of 12 | 42 |
| Case file (ours) | 24 of 25 | 10 of 12 | 35 |
| Recent history | 21 of 25 | 4 of 12 | 29 |
| Full history | 19 of 25 | 10 of 12 | 30 |
| Search past work | 18 of 25 | 8 of 12 | 27 |

No strategy showed private material to the client or to the other case's lawyer. Giving the agent more memory did not always give a better answer. The case file was improved after its first run, on the same requests. On a second model (gemini-3.1-flash-lite) it scored 21 of 25.

## 8. Where things are

| Folder or file | What is in it |
|---|---|
| `app.py` | The website |
| `lcf` | The agents, permissions, memory and search |
| `evals` | The experiments that compare the approaches |
| `tests` | Automatic checks |
| `docs` | This guide, the plans and the findings |
| `results` | What each run produced |

Tasks 3 (investigation), 4 (acting on new information) and 5 (testing and improving itself) are built and measured, but this guide does not cover them. See `README.md` and `docs/REPORT_EVIDENCE.md`.
