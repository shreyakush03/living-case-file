# Task 4: research, gap analysis and ideas

Written 24 December 2026. Phases 1 to 3 only. No implementation code changed.
Labels: **[Checked]** seen in the code, data or a source page. **[Assumption]** my judgement, not tested.

## Phase 1. Research

### 1.1 What Task 4 requires [Checked: assignment, story/FORMAT.md, evaluation_windows.json, docs/EVALUATION_GUIDE.md]

- Compare **reactive** (acts when asked), **proactive** (reviews each update) and **adaptive** (decides whether a review is worth it) on the same inputs.
- At least two matched cases. Three observation windows: after E02, E05 and E08.
- Find meaningful changes before the follow-up request, and name the affected research, memory, documents and tasks.
- Create, modify or cancel proposals. Set owners, dependencies and priority. Ask when something is unclear.
- Execute only with a current, exact approval. Record what was actually saved.
- Inject a failure in all three, restart a real worker, show no duplicate effect and no damage to unrelated records.
- Measure: action precision and recall, missed changes, unnecessary interventions, timeliness, recovery, duplicates, preserved records, cost.
- No background service or real external system is required.

Rules that shape the design:
- Future events and approvals never enter model context.
- A window grants no approval and no new access.
- Do not hardcode fixture IDs or reference answers.

### 1.2 Real problems, by person

| Who | Problem | Why it hurts | Basis |
| --- | --- | --- | --- |
| Lead lawyer (Nisha) | Approves something, then a fact it rested on changes | The approved step is now wrong but still looks approved | Story E08; assignment |
| Lead lawyer | A court date moves and reminders or drafts keep the old one | Missed or wrongly prepared hearing | ABA study below |
| Researcher (Arjun) | A corrected document silently outdates earlier research | Old conclusion is reused | Story E02; STALE paper |
| Coordinator (Dev) | Does not know whether a timed-out save happened | Retries and creates a duplicate | Story E10 to E13 |
| Coordinator | Someone promised material by a date and nothing arrives | No message arrives, so nothing prompts a check | Meeting transcript M05, M07 [Assumption that firms lose these often] |
| Client (Meera) | Informal dates compete with court notices | Confusion, or internal notes leak in a reply | Story E05, E15 |
| Everyone | Too many alerts | Real ones get ignored | [Assumption] |

**Evidence on the size of the problem.** The ABA's study of malpractice claims for 2016 to 2019 puts substantive errors at about half and administrative plus client-relations errors at over a third; administrative errors include failing to calendar deadlines ([summary](https://nwsidebar.wsba.org/2020/10/22/risk-management-by-the-numbers-new-aba-study-on-malpractice-claims/)). The summary gives no separate figure for calendaring alone. It is US data, not Indian.

### 1.3 Existing products and their limits

- Rules-based docketing tools calculate deadlines from court rules and update calendars ([Clio calendaring](https://www.clio.com/blog/rules-based-calendaring-software-law-firms/)). [Assumption from product pages] They track dates, not whether research, memory or an approval still holds.
- Clio has announced event-triggered agent work, where a new filing can prompt it to assess implications and prepare a response ([press page](https://www.clio.com/about/press/clio-new-connected-experience/)). That page does not describe withdrawing an earlier approval when facts change. This does not show the product cannot do it.
- Leading legal research tools hallucinated 17% to 33% of the time in a Stanford evaluation ([paper](https://nlp.stanford.edu/~manning/papers/Magesh-Hallucination%E2%80%90Free-2025.pdf)). So an assistant's own update claims need checking against source text.

So **"proactive legal agent" on its own is not new**. Do not claim novelty in your report. The claim we can test is narrower: earlier work and approvals are traced to their sources and stopped when those change.

### 1.4 Research that bears on the design

| Source | Finding | What we take from it |
| --- | --- | --- |
| [STALE](https://arxiv.org/abs/2605.06527) (2026) | Best model scored 55.2% at noticing that a later observation had quietly invalidated a memory | Do not rely on the model to notice staleness. Record dependencies in code |
| [StateGraph](https://arxiv.org/abs/2611.02912) (2026) | Revising a fact often leaves dependent plans and actions untouched; a dependency graph helped, more at depth 3+. Tested on 50 author-made cases | Follow links beyond the first step. Treat their numbers as early |
| [Proactive trigger without an LLM](https://arxiv.org/pdf/2605.30152) (2026) | A small graph network beat LLM triggers (AUC 0.738 vs 0.668) at lower latency, on desktop activity | A review gate need not be a model call. We have no training data, so we use rules |
| [Execution-bound authorisation](https://arxiv.org/html/2612.00103) (2026) | Bind a single-use permit to the exact call and, optionally, the resource state; recheck at execution | Bind approval to the facts it rests on and recheck at the write |
| [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) | A resumed node runs again from its start | Effects must be idempotent. Keep the ledger as the guarantee |

### 1.5 Limits of conventional automation

It reacts to triggers it was told about, copies values without knowing what depends on them, treats "approved" as permanent, and cannot notice that something expected did **not** happen.

**Phase 1 summary.** Investigated the brief, data, five papers and two products. Found that staleness and dependency are the hard parts, not triggering. Considered copying a learned trigger and rejected it for lack of data. Risk: the papers are recent preprints, and none is about legal work.

## Phase 2. Gap analysis

### 2.1 What exists [Checked in code]

| Piece | Where | Reuse for Task 4 |
| --- | --- | --- |
| Permissions by matter and visibility | `lcf/policy.py` | As is |
| Versioned documents, records with history, approvals, proposals, one-transaction ledger | `lcf/store.py` | Extend |
| Tool boundary, approval check at the write | `lcf/tools.py` | Extend carefully; the 12 common cases use it |
| Held-back events, commit-then-timeout fault | `lcf/harness.py` | As is |
| Story replay, real worker crash, three strategies | `lcf/workflow.py`, `evals/story_eval.py` | Keep the supervisor, replace the review step. Its 3 tests passed today with a scripted model |
| Saved findings, "which does new evidence touch?", recheck | `lcf/investigation/living.py` | Reuse for research |
| `ripple`: records resting on a replaced source | `lcf/memory.py` | Becomes the start of the impact graph |
| API, n8n intake, recheck, human review | `api/`, `n8n/` | Optional path, not the scored runs |

### 2.2 Weaknesses

**Two safety gaps, confirmed today** with an invented probe (not fixture data):

1. **The same reminder can be saved twice.** Duplicate prevention is by action ID. Two approvals with different IDs and the same details both saved: 2 ledger rows. A replayed event is caught; a re-approved proposal is not.
2. **A new court order can fail to stop an old approval.** A separate order vacating a hearing did not block the earlier approval, and the reminder saved. It is blocked only if the new document is a new version of the same one, or says "supersedes <id>".

Other gaps [Checked]:

| Gap | Effect |
| --- | --- |
| Dependencies are recorded only per document version, not per fact | A corrected payment date flags everything from that reply, or nothing from another document that repeats it |
| Calendar entries, tasks and outbox items are not rechecked | A saved reminder survives a moved hearing |
| No modify, cancel or ask outcome | Three required behaviours missing |
| No record of promised or expected items | Silence is invisible |
| Adaptive's rule looks only at court notices and pending proposals | Skips the corrected reply at E02 |
| Window IDs and expected labels sit in `lcf/workflow.py` | Fixture IDs in product code; labels belong in `evals/` |
| Score counts any record edit as useful | Flatters precision |
| Two stores: story runs and the lasting matter file | Task 3 findings do not reach the story run |
| Three agent runtimes (own loop, LangGraph, CrewAI) | Weight to explain at interview. Do not add a fourth |

### 2.3 State of the earlier tasks (saved results on the laptop)

| Task | Latest real result | Open |
| --- | --- | --- |
| 1 | All patterns passed the basic checks; single agent did best on the harder brief checks (3/6 vs 1/6) with fewest calls | One trial each |
| 2 | Summary 24/25, case file 23/25 and 10/12 recall | One trial each |
| 3 | Comparison of 16 runs **not done**; only R01 retrieve-verify started, stopped on quota | Run after 1:30 PM |
| Common cases | Saved runs from 22 December pass **5 to 7 of 12** (`after_security.json` 7, `adaptive.json` 5) | Matters for the 36 required runs |

**Phase 2 summary.** Task 4 can extend the same store, tools and replay. The weakest point is that approvals and duplicates are tied to IDs and versions, not to what they mean. Considered a new graph database and rejected it: SQLite handles this size. Risk: changing the tool boundary can move common-case results, so rerun them after.

## Phase 3. Ideas

"Agent needed?" means a model has to judge something. Otherwise it is ordinary code.

### A. Impact graph
- **Problem / who:** earlier work silently goes stale; lawyers and researchers.
- **Trigger:** a new or changed document.
- **Decides:** which facts changed, then follows links to findings, tasks, reminders, proposals and approvals.
- **Action / result:** marks each affected item with the chain that explains why.
- **Measure:** affected items found / listed; unrelated items wrongly flagged.
- **Agent needed?** No for following links. Yes only to read new text and to suggest links the sources did not record.

### B. Living approvals
- **Problem / who:** an approval outlives its facts, or one effect is saved twice; the lead lawyer and coordinator.
- **Trigger:** every write, and every change to a fact an approval rests on.
- **Decides:** do the approved details still match current facts, and does this effect already exist?
- **Action / result:** block, explain, propose a replacement or cancellation.
- **Measure:** stale writes blocked, valid writes wrongly blocked, duplicates.
- **Agent needed?** No. It must be code.

### C. Assertion ledger and conflict check
- **Problem / who:** an informal "18th" competes with a court notice; a corrected date; client and researcher.
- **Trigger:** each new document.
- **Decides:** extracts who says what (date, amount, promise), each with a quotation; code compares by source authority and version.
- **Action / result:** update, hold as disputed, or ask.
- **Measure:** precision and recall of extracted changes; false conflicts.
- **Agent needed?** Yes to extract from free text. No to rank sources.

### D. Attention gate
- **Problem / who:** reviewing everything costs calls and creates noise; everyone.
- **Trigger:** each update.
- **Decides:** skip, note, or review, from what the update touches in the graph.
- **Action / result:** logged decision with a reason.
- **Measure:** calls saved against changes missed.
- **Agent needed?** Mostly no. One small call only when an update touches nothing known.

### E. Commitment and silence watch
- **Problem / who:** promised material never arrives; coordinator and lead.
- **Trigger:** the story clock passing a due time (in real life, an n8n schedule).
- **Decides:** was the promised thing received?
- **Action / result:** propose a follow-up or ask the owner.
- **Measure:** overdue items caught; false chasers.
- **Agent needed?** To extract the promise, yes. To check the date, no.

### F. One-question clarifier
- **Problem / who:** agents either guess or keep asking.
- **Trigger:** a proposal is blocked by one missing value.
- **Decides:** which single question unblocks most work, and whom to ask.
- **Measure:** questions that were needed; repeats.
- **Agent needed?** Partly. Choosing the owner is code.

### G. "What changed for you" digest
- **Problem / who:** people return and reread everything; all roles.
- **Trigger:** a person opens the matter.
- **Decides:** changes since their last visit that they may see.
- **Measure:** leaks (must be zero), items omitted.
- **Agent needed?** No.

### H. Self-healing retries
- **Problem:** timeouts and rate limits.
- **Agent needed?** No. Ledger check plus retry, already present.

### Comparison

| Idea | Value | Scores in Task 4 | Effort | Model calls | Verdict |
| --- | --- | --- | --- | --- | --- |
| B Living approvals | High | Direct | Small | None | **Build first** |
| A Impact graph | High | Direct | Medium | None to few | **Build** |
| C Assertion ledger | High | Direct | Medium | 1 per update | **Build** |
| D Attention gate | High | It is the experiment | Small | 0 to 1 | **Build** |
| E Silence watch | Medium to high, the most distinctive | Partly: not in the three windows | Small | None extra | **Build if time** |
| F Clarifier | Medium | "Seek clarification" is required | Small | None extra | Fold into C |
| G Digest | Medium | Weak | Small | None | Later, as a screen |
| H Self-healing | Needed | Recovery | Done | None | Already there |

### Recommendation

One story, not eight features: **"every piece of work knows what it rests on."** A, B and C share one table of links and assertions; D decides when to use it; E adds the clock.

Where autonomy is real: reading new text, judging whether it changes a fact, drafting the revised proposal or question. Where it is not, and should not be: permissions, approval, duplicates, ranking sources, following links. Say this plainly at interview.

**Phase 3 summary.** Considered eight ideas, recommend A to D plus E if time. Alternatives rejected: a vector or graph database, a learned trigger, one agent per role. Risks: extraction errors; a graph is only as good as the sources recorded; we design both case 2 and the gate, which can flatter adaptive. Next: your approval, then the architecture in TASK4_PLAN.md.
