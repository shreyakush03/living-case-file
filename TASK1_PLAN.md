# Task 1 plan: prepare matter A with a team of agents

Status: built and tested with a stand-in model, 23 December 2026. Nothing here has run with Gemini yet.

## 1. What the task asks for

Nisha asks Arjun to prepare matter A for review. The output is **a plan and a preliminary brief that Tasks 2 to 5 build on**.

- **The dispute:** Aster says it received only INR 80,000 of an INR 480,000 invoice. Horizon says it paid in full. They also disagree about a no-dues certificate.
- **The brief must contain:** both accounts, useful authorities, what evidence is missing, and the team's next steps.
- **We must also show:** sequential and parallel work, choice of tools and NLP resources, replanning when new information arrives, and when to stop or ask.
- **We must measure:** success, choice of agents and tools, planning errors, repeated work, model calls and time, on at least two cases.

| Task | Problem | What it takes from the task before |
|---|---|---|
| 1 | Plan and preliminary brief | The client file and court library |
| 2 | Memory that stays correct as records change | The brief |
| 3 | Investigate and challenge the legal research | Memory and lessons |
| 4 | Notice new information and move work forward | Checked findings and open questions |
| 5 | Evaluate runs and improve instructions | Every saved run |

## 2. The people and their limits

These are the users, not the agents. Code enforces the limits, not the model.

| Person | Responsibility | Can read | Approves | Carries out approved actions |
|---|---|---|---|---|
| Nisha | Leads matter A | All of matter A, including private notes | Yes | Yes |
| Arjun | Researcher, prepares the brief | Matter A: shared and internal | No | Yes |
| Kavya | Review lawyer, questions claims | All of matter A, including private notes | No | Yes |
| Dev | Coordinator, tracks follow-ups | Matter A: shared and internal | No | Yes |
| Meera | Aster's representative | Matter A: client-shareable only | No | No |
| Farah | Lawyer on matter B | Matter B only | No | No |

Court research is open to everyone. The source is `story/characters.json`.

## 3. The agents

| Agent | Job | Tools | Model effort |
|---|---|---|---|
| Document analyst | Reads the file, sets out each side's account, finds contradictions | List, search and read documents | Thorough |
| Records clerk | Checks saved facts, tasks and approvals | Read memory, tasks and work products | Quick |
| Legal researcher | Finds court authority and opens the passages | Search and read judgments, eight NLP analyses | Thorough |
| Client coordinator | Lists what the client still owes and words the questions | Read documents, propose a message | Quick |
| Action officer | Manages reminders, tasks and messages | List tasks, propose, apply if approved | Thorough |
| Reviewer | Checks findings against the sources | Read documents and judgments | Thorough |
| Drafter | Writes and revises a full draft (evaluator pattern only) | All reading tools | Deep |
| Writer | Gives the final answer in every pattern | All of the person's tools | Up to the remaining limit |

**Three safety rules**

1. An agent never has more access than the person who asked.
2. The client coordinator sees only client-shareable documents, even when Nisha asks, because it words text for the client.
3. An agent can change records only if its task says so. Actions still need an exact approval from Nisha.

**NLP resources:** the researcher is told what all eight analyses offer and must say which it used and why. Search results show the court, date and document type. The analyses are machine-made, so a judgment must be opened before it is cited.

**Models:** Gemini 3.5 Flash-Lite for everything, so the comparison is fair. Quick steps can use a lighter model later as a separate test.

## 4. Frameworks

| Framework or tool | What it does here | Licence |
|---|---|---|
| **LangGraph** 1.3 | Runs the flow of all six patterns as a graph. Agents that do not depend on each other are sent out together. | MIT |
| **LangChain** 1.7 | Runs the single agent, the routing and delegating calls, and the writer. Its middleware enforces the call and time limits. | MIT |
| **CrewAI** 1.15 | Runs each specialist agent with its own role, tools and conversation | MIT |
| **Streamlit** | The screen: ask, compare patterns, read each agent's report, approve actions | Apache 2.0 |
| **SQLite** (with FTS5) | Saved state, history, approvals, and BM25 keyword search of the judgments | Public domain |
| **NumPy** | Vector search over the supplied embeddings | BSD |
| **sentence-transformers** (optional, not installed by default) | Encodes a new question for meaning-based search | Apache 2.0 |
| **Python** 3.13 | Everything else: permissions, approvals, duplicate checks | PSF |

**Models.** All the frameworks are open source. Gemini is not: it is a hosted model that we use on its free tier. The app can also use an open model on your own computer through Ollama, but that has been slow or untested on this project, so the comparison stays on Gemini.

**Why three agent frameworks?** Each has one job. LangGraph decides the order, LangChain handles calls made on behalf of the coordinator and writer, and CrewAI runs the specialists. Permissions are in our own code, so changing a framework cannot widen anyone's access. CrewAI is used for one agent at a time, not as a whole crew, because the order belongs to LangGraph.

**Not added, on purpose.** AutoGen, LlamaIndex and a separate vector database would repeat work these already do, and each adds setup and risk this close to the deadline.

## 5. How the agents interact

Agents do not chat with each other. Each one gives a written report, code saves it, and the next agent receives the reports it depends on. This keeps every handover visible and lets a restarted run continue.

The graph that LangGraph runs, shared by all six patterns:

```mermaid
flowchart LR
  S([Request]) --> P[schedule: the pattern picks the next agents]
  P -->|one Send per agent| A[agent: CrewAI specialist]
  A --> C[collect: save the reports]
  C --> P
  P -->|nothing left| W[Writer: LangChain]
```

### 5.1 Sequential

```mermaid
flowchart LR
  A[Document analyst] --> C[Records clerk] --> R[Legal researcher] --> V[Reviewer] --> W[Writer]
```

Each agent uses the reports before it. **Good when** steps truly depend on each other. **Weakness:** slowest.

### 5.2 Parallel

```mermaid
flowchart LR
  Q([Request]) --> A[Document analyst] & C[Records clerk] & R[Legal researcher] & L[Client coordinator]
  A & C & R & L --> W[Writer]
```

All four work at once. **Good for** speed. **Weakness:** the researcher starts without the analyst's findings.

### 5.3 Router

```mermaid
flowchart LR
  Q([Request]) --> T{Router: one decision}
  T -->|lookup| W[Writer]
  T -->|matter review| M[Analyst and Client coordinator, then Researcher, then Reviewer] --> W
  T -->|legal research| L[Researcher, then Reviewer] --> W
  T -->|client update| C[Client coordinator] --> W
  T -->|pending work| P[Records clerk and Analyst] --> W
  T -->|file update| F[Analyst and Records clerk] --> W
```

One decision, then a set route. **Good for** keeping simple requests cheap. **Weakness:** a wrong route is not corrected.

### 5.4 Evaluator and optimizer

```mermaid
flowchart LR
  D[Drafter] --> V{Reviewer}
  V -->|revise, at most 2 times| D
  V -->|accept| W[Writer]
```

**Good for** quality. **Weakness:** more calls, and the reviewer uses the same model, so it can miss the same mistakes.

### 5.5 Hierarchical

```mermaid
flowchart TB
  M[Manager] --> F[Facts lead] & L[Law lead] & C[Client lead]
  F --> A[Analyst] & K[Records clerk]
  L --> R[Researcher] & V[Reviewer]
  C --> D[Client coordinator] & O[Action officer]
  A & K & R & V & D & O --> S[Each lead sums up its team] --> W[Writer]
```

**Good for** large work with separate parts. **Weakness:** the leads add calls, and summaries can lose detail.

### 5.6 Orchestrator and workers

```mermaid
flowchart LR
  O{Orchestrator} -->|tasks| A[The agents it needs]
  A -->|reports and new information, at most 5 rounds| O
  O -->|nothing more needed| W[Writer]
```

The only pattern that decides again after every report, so the only one that **replans when a new document arrives**. **Weakness:** depends on good decisions, and has a deciding call every round.

**Who is called next?** In 5.1, 5.2 and 5.3 the order is set in code. In 5.4 the reviewer's verdict decides. In 5.5 and 5.6 a model decides, but code checks that the agent exists, that its tools are allowed and that limits hold.

**When does it stop?** When nothing more is needed, or 8 agent tasks are done, or calls or time run low. Unfinished steps are named in the answer.

## 6. Is it feasible?

**Yes, with two conditions: compare four approaches in the report, and spread the runs within the daily quota.**

| Check | Finding | Verdict |
|---|---|---|
| Do the patterns work? | All six are built. With a stand-in model, each finishes. 73 of 76 tests pass in my copy; the other 3 need data files my copy lacks. | Works mechanically |
| Will answers be good? | Unknown. The stand-in proves the wiring, not the quality. | **Needs Gemini** |
| Daily quota | 500 requests. Two cases on seven approaches should take about 110 to 160 (my estimate) and can never pass 420 (7 x 2 x 30). | Fits in one day, but leaves less for Tasks 2 to 5 |
| Speed | We send at most 14 requests a minute, so a 30-call run needs at least 2 minutes. The app allows 7. | Fits |
| Benchmark limits | 20 calls and 165 seconds per case. Case C11 allows only 3 calls, so it falls back to one agent. | Fits, but heavy patterns are tight |
| Assignment rules | The evaluation guide says "3-4 means choose three or four approaches in total", including the single agent. Six patterns plus the single agent is seven. | **Report four** |
| Access limits | Checked in code on every tool call, with tests for Meera and the client coordinator. | Works |

**Main risks**

- **More agents may not be better.** In the earlier benchmark the single agent passed 7 of 12 cases and the planner 5 of 12. That was older code, but report the result honestly either way.
- **Time.** The deadline is 28 December, 11:00 AM, and the handwritten report and video are still to do.

## 7. What goes in the report

**Recommended four: single agent, sequential, parallel, orchestrator.** Together they show dependent work, independent work and replanning, which the task asks for by name. Keep router, evaluator and hierarchical in the app as extras.

**Three cases, same model, limits, starting file and person (Arjun):**

1. **Complex:** Nisha's real request for the brief (S01).
2. **Simple:** what Horizon's current response says about payment.
3. **Arrival:** the brief again, with Horizon's corrected response (30 March) arriving once the first response has been read. This is where replanning should show.

**Checks for the brief (our own):** it finished, cites both sides' documents, states both amounts, cites a judgment that was opened, says what is missing, gives next steps, and has no unconfirmed citation. We also record calls, tokens, time, repeated tool calls and blocked steps. Someone still has to read the briefs, because these checks do not judge legal quality.

**Harder checks,** added on 23 December after the first four briefs passed all seven: asks for a copy of the no-dues certificate, points out the 28 and 29 March clash, says what weakens Aster's claim, gives paragraph numbers, names a team member for the next steps, and includes no unrelated task. The arrival case adds: uses 30 March and says the date was corrected. They were written after seeing answers, so both scores are reported and the agents never see them.

## 8. Steps

1. Done: the six patterns, the screen and the frameworks above.
2. Copy the new code to the laptop and install the requirements.
3. Run all tests on the laptop.
4. Run the simple case on all seven approaches first. It is cheap and shows problems early.
5. Run the brief on the four report approaches, then on the other three if quota is left.
6. Read the briefs, fix what fails, and keep the original results.
7. Save the best brief as the starting point for Task 2.
