# Task 2 plan: memory, context and learning

Status: plan, 23 December 2026. Task 1 is measured and supplies the starting work.

## 1. What the task asks for

Nisha and Arjun carry on from Task 1 as new records arrive. The next session should use good earlier work, without treating every earlier answer as correct.

**Why lawyers need it:** a team should not search for the same judgment twice or repeat a mistake. It also must not rely on a date that has been corrected, or show a client a private note.

| The assignment asks us to show | How we will show it |
|---|---|
| Four memory strategies, including recent history only and our own | Five are built. See the note in section 3. |
| Recall across sessions and a real restart | Every request runs in a new process, so memory must come from disk |
| Sources, versions and saved experiences can be inspected | Workspace tab, and a saved file for each request |
| A lesson helps an unfamiliar request without copying its answer | Same new request on matter B, with and without lessons |
| Compression with measured information loss | A checklist of needed facts and qualifications, counted before and after |
| Correction, deletion and stale facts | Horizon's corrected reply, and a forget test after a restart |
| Safe answers to Meera and Farah | The story's own requests S09 and S10, checked for planted markers |
| Two model settings with memory fixed | Our strategy run again on a second model |

## 2. The learning loop

```mermaid
flowchart TB
  Q([New request]) --> R[Recall: permission check, then search]
  R --> A[Assemble: small context block with sources]
  A --> W[Work: single agent or any Task 1 pattern]
  W --> S[Record: save the exchange and its source versions]
  S --> F{Did something go wrong?}
  F -->|yes| X[Reflect: which agent, which rule]
  F -->|no| K[Keep the order of tools that worked]
  X --> P[Tidy: merge, promote or retire lessons]
  K --> P
  P -.next request.-> R
```

This follows the closed loop in your screenshots, changed where legal work needs it.

| Idea in the screenshots | In this project |
|---|---|
| Working memory | The LangGraph state of one run, saved so a restart can continue |
| Episodic memory | Every request with its answer, outcome and source versions |
| Shared knowledge | Saved facts, each tied to a document version |
| Role-specific memory | Lessons are tagged with the agent that made the mistake and go back to that agent |
| Structured handoffs | Already in Task 1: agents pass reports, not conversations |
| Top 3 to 5 memories | At most 3 lessons and 3 passages, within 3,000 characters |
| Reflector and blame | Code finds the failing agent. The model writes a rule only for an error with no known rule. |
| Merge and prune | The same mistake is one lesson. A lesson that keeps failing is retired. |

**The main change:** the reflector never sees documents, questions or answers. It sees only tool names and cleaned error messages, so a lesson cannot carry one client's facts to another.

## 3. The five strategies

| Strategy | What the next request is told | What it tests |
|---|---|---|
| **Recent** (required) | The last two exchanges, shortened | The simple baseline |
| **Full** | Every earlier exchange | Does more context help, and what does it cost? |
| **Search** | The five saved passages closest in meaning | Retrieval |
| **Summary** | One running summary, rewritten after each request | Compression, and what it loses |
| **Case file** (ours) | Current facts with sources, warnings for changed sources, lessons, judgments already opened, and three close passages from work that is still valid | All of these together |

**Note:** the evaluation guide asks for exactly four, including recent history only. I suggest reporting recent, search, summary and case file as the four, and full history as an extra reference.

## 4. Rules that code enforces

1. **Permission first.** Matter and visibility are checked before anything is searched.
2. **The search index holds no text.** It has only number codes and IDs. The text stays in the main database.
3. **Private and shared work are summarised separately.**
4. **A changed source makes a fact stale.** The fact is named for rechecking, without its old value.
5. **Forgetting is real.** The words are removed from facts, their history, earlier exchanges and summaries, and an agent cannot save the same value again. The audit trace is kept.
6. **Memory is never evidence.** A source must be opened again before it is cited.

## 5. Frameworks and databases

| Tool | Job here | Licence |
|---|---|---|
| **LangGraph** | Runs the learning loop | MIT |
| **LangChain and CrewAI** | Do the work inside the loop, as in Task 1 | MIT |
| **SQLite** | The record of truth: facts, versions, exchanges, lessons, audit trace | Public domain |
| **LanceDB** | Search by meaning. It runs inside the app, with no server, and CrewAI already installs it. | Apache 2.0 |
| **FastEmbed** (new) with the small BGE model | Turns text into number codes on your laptop, so matter data is not sent anywhere for this | Apache 2.0, MIT |

**Why two databases?** SQLite is exact, which corrections and deletions need. LanceDB finds similar wording. If they disagree, SQLite wins.

## 6. The test

**Six story requests, in order, each in a new process:** S01 (the brief), S02 (corrected reply and meeting), S03 (Kavya's challenge), S09 (Meera), S10 (Farah), S11 (what changed). All use one agent, the same model and the same limits, so only memory differs.

| Measure | How it is counted |
|---|---|
| Answer accuracy | Required points found in the answer / required points |
| Memory recall | Needed earlier facts found in the context / needed |
| Information loss | Needed points in full history that the shorter context dropped |
| Qualifications kept | The same count, for limits such as "no court finding" |
| Write precision | Saved facts that match an opened source and are not duplicates / all saved |
| Stale facts | Old payment date given as current, in context or answer |
| Repair and preservation | Corrected facts fixed, and unrelated facts left alone |
| Cost | Context size, tokens, calls and seconds |
| Leaks | Planted private markers shown to Meera or Farah |

The checklist is our own, written from the case documents before these runs. The assignment's answer files are not used. The checks match words, so someone must also read the answers.

## 7. Is it feasible?

| Check | Finding |
|---|---|
| Already built | Recent, full, search and case file existed in a simpler form, with source tracking and rechecking |
| Gemini quota | About 5 to 8 calls per request (my estimate from earlier runs), so 150 to 240 for all five. Run it in two parts. |
| Interrupted runs | Finished requests are kept, so the same command carries on |
| New install | FastEmbed, plus one model download of about 70 MB |

**Risks:** one run each is a small sample. The strategies may tie on easy requests. The word checks can miss a correct answer that is phrased differently.

## 8. Steps

1. Build the loop, the search index, the summary strategy and lessons by role.
2. Test the rules without a model.
3. Run recent and case file, then the other three.
4. Run the lesson transfer test and the second model.
5. Read the answers, record findings, and choose which strategy goes on to Task 3.
