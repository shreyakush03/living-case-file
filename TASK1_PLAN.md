# Task 1 plan: prepare matter A with a team of agents

Status: draft for Shreya to approve, 23 December 2026. Nothing here has run with Gemini yet.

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

## 4. How the agents interact

Agents do not chat with each other. Each one gives a written report, code saves it, and the next agent receives the reports it depends on. This keeps every handover visible and lets a restarted run continue.

```
 task + allowed tools            report
 coordinator ------------> agent ------------> saved state
      ^                                            |
      +------- reports the next step needs --------+
```

LangChain runs the deciding calls and the writer. CrewAI runs the agents.

### 4.1 Sequential

```
Analyst -> Records clerk -> Researcher -> Reviewer -> Writer
```
Each agent uses the reports before it. **Good when** steps truly depend on each other. **Weakness:** slowest.

### 4.2 Parallel

```
          +-> Analyst ------------+
Request --+-> Records clerk ------+--> Writer
          +-> Researcher ---------+
          +-> Client coordinator -+
```
All four work at once. **Good for** speed. **Weakness:** the researcher starts without the analyst's findings.

### 4.3 Router

```
Request -> Router -+-> lookup:         Writer only
                   +-> matter review:  Analyst + Client coordinator -> Researcher -> Reviewer
                   +-> legal research: Researcher -> Reviewer
                   +-> client update:  Client coordinator
                   +-> pending work:   Records clerk + Analyst
                   +-> file update:    Analyst + Records clerk
                                       ... then the Writer
```
One decision, then a set route. **Good for** keeping simple requests cheap. **Weakness:** a wrong route is not corrected.

### 4.4 Evaluator and optimizer

```
Drafter -> Reviewer -- accept --> Writer
   ^           |
   +- revise --+   (at most 2 revisions)
```
**Good for** quality. **Weakness:** more calls, and the reviewer uses the same model, so it can miss the same mistakes.

### 4.5 Hierarchical

```
                 Manager
      +-------------+--------------+
  Facts lead     Law lead      Client lead
   Analyst       Researcher    Client coordinator
   Clerk         Reviewer      Action officer
      +-------------+--------------+
        each lead sums up its team -> Writer
```
**Good for** large work with separate parts. **Weakness:** the leads add calls, and summaries can lose detail.

### 4.6 Orchestrator and workers

```
Orchestrator -> gives tasks to the agents it needs
      ^                      |
      +------ reports -------+   repeat, at most 5 rounds
      |
      +-> nothing more needed -> Writer
```
The only pattern that decides again after every report, so the only one that **replans when a new document arrives**. **Weakness:** depends on good decisions, and has a deciding call every round.

**Who is called next?** In 4.1, 4.2 and 4.3 the order is set in code. In 4.4 the reviewer's verdict decides. In 4.5 and 4.6 a model decides, but code checks that the agent exists, that its tools are allowed and that limits hold.

**When does it stop?** When nothing more is needed, or 8 agent tasks are done, or calls or time run low. Unfinished steps are named in the answer.

## 5. Is it feasible?

**Yes, with two conditions: compare four approaches in the report, and spread the runs within the daily quota.**

| Check | Finding | Verdict |
|---|---|---|
| Do the patterns work? | I built a draft of all six. With a stand-in model, each finished as Arjun and as Meera. 73 of 76 tests pass in my copy; the other 3 need data files my copy lacks. | Works mechanically |
| Will answers be good? | Unknown. The stand-in proves the wiring, not the quality. | **Needs Gemini** |
| Daily quota | 500 requests. Two cases on seven approaches should take about 110 to 160 (my estimate) and can never pass 420 (7 x 2 x 30). | Fits in one day, but leaves less for Tasks 2 to 5 |
| Speed | We send at most 14 requests a minute, so a 30-call run needs at least 2 minutes. The app allows 7. | Fits |
| Benchmark limits | 20 calls and 165 seconds per case. Case C11 allows only 3 calls, so it falls back to one agent. | Fits, but heavy patterns are tight |
| Assignment rules | The evaluation guide says "3-4 means choose three or four approaches in total", including the single agent. Six patterns plus the single agent is seven. | **Report four** |
| Access limits | Checked in code on every tool call, with tests for Meera and the client coordinator. | Works |

**Main risks**

- **More agents may not be better.** In the earlier benchmark the single agent passed 7 of 12 cases and the planner 5 of 12. That was older code, but report the result honestly either way.
- **Time.** The deadline is 28 December, 11:00 AM, and the handwritten report and video are still to do.

## 6. What goes in the report

**Recommended four: single agent, sequential, parallel, orchestrator.** Together they show dependent work, independent work and replanning, which the task asks for by name. Keep router, evaluator and hierarchical in the app as extras.

**Two cases, same model, limits, starting file and person (Arjun):**

1. **Complex:** Nisha's real request for the brief (S01).
2. **Simple:** what Horizon's current response says about payment.

**Checks for the brief (our own):** it finished, cites both sides' documents, states both amounts, cites a judgment that was opened, says what is missing, gives next steps, and has no unconfirmed citation. We also record calls, tokens, time, repeated tool calls and blocked steps. Someone still has to read the briefs, because these checks do not judge legal quality.

## 7. Steps

1. Shreya approves or changes this plan.
2. Finish the screen: choose a pattern, see each agent's report, and see who can do what.
3. Run all tests on the laptop.
4. Run the simple case on all seven approaches first. It is cheap and shows problems early.
5. Run the brief on the four report approaches, then on the other three if quota is left.
6. Read the briefs, fix what fails, and keep the original results.
7. Save the best brief as the starting point for Task 2.
