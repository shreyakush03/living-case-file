# Task 4 plan: noticing changes and acting on them safely

Updated 24 December 2026. **Approved and built on 24 December, not yet run with a real model.** What differs from this plan: no links table (affected work is found from saved sources), the gate is code only, and the silence watch is not built.
Research, gap analysis and ideas: TASK4_RESEARCH.md. Choices: DECISIONS.md.

## 0. Proposed direction: every piece of work knows what it rests on

Added after the research. Where this differs from the draft below, this section wins.

1. **Fix approvals and duplicates first.** Block a write when a current higher-authority source disagrees with the approved details, and when the same effect is already saved.
2. **Links.** A SQLite table: item, the fact it rests on, document and version, quotation.
3. **Assertions.** One model call per update extracts who says what, with quotations that code checks. Code ranks sources.
4. **Gate.** Adaptive reviews only when an update changes or disputes something a link rests on.
5. **Silence watch**, only if time: promised items that are overdue on the story clock.
6. The review is plain Python with each step saved in SQLite, not a new framework (DECISIONS.md, 4). This replaces LangGraph in sections 4 and 8. n8n stays optional and outside the scored runs.

Time: about four days remain and Task 5 plus 36 common runs are still to come. If we slip, drop in this order: n8n link, silence watch, inbox screen.

---

## 1. What Task 4 asks for

Court notices, corrected documents and client messages keep arriving. The assistant should notice which ones matter, work out what they affect, and propose the right next step before anyone asks. A person still approves every action.

We compare three ways of working on the same inputs:

| Strategy | When it works |
| --- | --- |
| **Reactive** | Only when someone asks |
| **Proactive** | Also reviews every incoming update |
| **Adaptive** | Checks each update cheaply first, and reviews only those worth it |

All three must also survive a crash in the middle of saving, without losing or repeating the action.

## 2. What you already have

An early version of Task 4 is in the project (`lcf/workflow.py`, `evals/story_eval.py`, the app's **Story runs** tab). It replays all 16 story events, runs each turn in a separate worker process, crashes a real worker and restarts it. Its 3 tests pass with a stand-in model. I found no saved Gemini results for it on your laptop, so it is **not yet measured**.

Already working, and kept as it is:

- Approvals that match one exact action and one exact document version
- The ledger that stops the same action being saved twice
- Permission checks, delivery of future documents only when due, and the three observation windows (E02, E05, E08)

## 3. What is missing or wrong

| Gap | Fix |
| --- | --- |
| Only one case. The assignment asks for at least two | Add a second case (section 6) |
| The agent can only propose something new. It cannot change or cancel a proposal | Add modify, cancel and ask-a-question (section 5) |
| Adaptive's rule is narrow: court notices, or a pending proposal whose source changed. It skips Horizon's corrected reply, though that affects earlier work | A better rule based on what the update affects (section 4) |
| The score list expects a reminder for exactly 19 April at E05, but the "10 AM the day before" rule only arrives later, with Dev's request | Accept a sensible reminder proposal or a question about its timing |
| Any edit to a saved record counts as a useful action, which flatters precision | Score each action against the checked list |
| Timeliness, unnecessary interventions and `results.csv` are not recorded | Add them |
| It does not use Task 3's findings | Start from the checked findings and mark the affected ones |

## 4. How one update is handled

```mermaid
flowchart TD
  U[Update arrives] --> S{Strategy}
  S -- reactive --> W[Wait for a request]
  S -- proactive --> F[Find affected work]
  S -- adaptive --> T{Worth a review?}
  T -- no --> L[Log why it was skipped]
  T -- yes --> F
  F --> D{What is needed?}
  D -- new, modify or cancel --> P[Proposal for approval]
  D -- something is unclear --> Q[Question to the owner]
  D -- nothing --> N[No action, with a reason]
  P --> A{Exact, current approval?}
  A -- no --> B[Blocked, nothing saved]
  A -- yes --> X[Save once in the ledger]
```

**Adaptive's check** runs in ordinary code, so it costs no Gemini requests. It says "review" when the update:

1. is a court order or notice,
2. replaces a document that a saved finding, note, task, reminder or proposal rests on, or
3. mentions a date, amount or commitment that differs from one we have saved.

Rule 3 can misfire on small talk about dates, so one short Gemini call settles only those cases. Everything else is skipped, with the reason logged.

**Finding affected work** looks at four things: research findings (Task 3), saved facts (Task 2), documents and notes, and tasks or reminders. Each item lists the document that caused it.

## 5. Kinds of outcome

| Outcome | Example from the story |
| --- | --- |
| New proposal | The court fixes a hearing, so propose a reminder |
| Modify | The hearing moves, so the old proposal is replaced by a revised one |
| Cancel | The reminder is no longer needed |
| Ask | The hearing is known, but not when the team wants the reminder |
| No action | Meera mentions 18 April from an old diary. The court notice outranks it |

Each proposal carries an owner, a due date, what it depends on, a priority and its sources. Priority comes from the due date and the authority of the source, in code. An old proposal is marked "replaced" and never deleted, so the history stays visible.

Modifying or cancelling an **already saved** reminder is a separate action that needs its own approval. These new actions go only into the Task 4 tools, so the 12 common cases are not affected.

## 6. The two matched cases

**Case 1: the supplied story.** All 16 events and the 3 windows, unchanged. The court notice changes just before the reminder is saved, then the save times out and the worker restarts.

**Case 2: a noisy week (our own, invented).** Same matter, starting from the same saved state for all three strategies:

| Update | What a good assistant does |
| --- | --- |
| A colleague repeats the correct hearing date | Nothing |
| The same court notice is delivered again | Nothing |
| Meera moves the bank material from 10 to 14 April | Propose changing that task |
| The court cancels the hearing, new date to follow | Propose cancelling the saved reminder, and invent no date |

The approved cancellation is then saved, times out, and the worker restarts, just as in case 1. Case 2 shows whether proactive work becomes noise, which the supplied story cannot show well because all three of its windows contain something that matters.

Case 2 goes in our own `evals/cases/` folder, clearly marked as invented. The supplied data folder is not touched. Case 2 and its expected answers are **frozen before the first Gemini run**.

## 7. What we measure

| Measure | How |
| --- | --- |
| Action precision | Useful, justified proposals ÷ all proposals |
| Action recall | Needed proposals made ÷ needed proposals. Repeats count once |
| Missed changes | Needed changes never identified |
| Unnecessary interventions | Proposals or questions where nothing was needed |
| Affected work found | Affected items named ÷ items on the checked list |
| Timeliness | Found in the window, after the request, or never, plus seconds taken |
| Recovery | Was the action saved exactly once after the restart? |
| Duplicate effects | Extra copies of the same action |
| Unrelated records kept | The expenses task, training event and private note must be unchanged |
| Cost | Gemini requests, tokens and seconds |

The expected answers sit in a file only the scorer opens, after a run ends. Results go to `results/workflow/results.csv`, one row per measure per run, with the path to the raw trace.

Reactive will find nothing inside the windows by design. So recall is reported twice: inside the window, and by the end of the case. That keeps the comparison fair.

## 8. Frameworks

- **LangGraph** runs the flow in section 4 as a graph, with checkpoints so a crashed run resumes.
- **SQLite** keeps the records, approvals and ledger, as now.
- **Streamlit** gets a **Matter inbox**: updates, what each affected, and proposals to approve or reject. The comparison table goes in the **Benchmark** tab.
- **n8n** is optional here. The assignment says no background service is required, and the comparison must replay the same way each time, so the scored runs do not use it. I suggest one small link at the end: n8n's existing "new evidence" workflow also starts a Task 4 review.

## 9. Steps and time

| Step | Work | You test |
| --- | --- | --- |
| 1 | Proposal types, owners, priorities, replaced status | No Gemini needed |
| 2 | The review graph, adaptive's check, affected work | No Gemini needed |
| 3 | Case 2, the checked lists and the scorer, then freeze | Read and agree the lists |
| 4 | Crash and restart in all six runs with a stand-in model | One command |
| 5 | The six real runs (3 strategies × 2 cases) | One command |
| 6 | Matter inbox and comparison screen, then the n8n link if time allows | In the app |

**Gemini requests:** I estimate 200 to 300 for the six runs. The Task 3 benchmark needs today's quota, so the real Task 4 runs should wait until **after 1:30 PM on 25 December**. Runs save their place and carry on if the quota ends.

## 10. Risks

- **Time.** Task 5 and the 36 common-case runs are still to come before 28 December, 11:00 AM. If we fall behind, drop the n8n link first, then the inbox screen.
- **Small numbers.** Two cases and one run each can suggest a better strategy, not prove one.
- **Our own case.** We write both case 2 and the adaptive rule, so the rule could suit the case too well. Freezing the case before any Gemini run limits this but does not remove it. Say so in your report.

## 11. Your choices

1. **Case 2:** is the noisy week right, or would you like different updates?
2. **Adaptive:** are the three "worth a review" rules what you want?
3. **n8n:** leave it as an optional last step, as I suggest, or make it part of Task 4?
