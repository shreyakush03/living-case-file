# Evidence for the report

Measured facts and where they are saved, question by question. These are not answers: the report is
handwritten in your own words. Updated 27 December 2026.

**Before you quote a number**
- Almost everything is **one run per cell**. Small differences mean little.
- **Main model: NVIDIA** (`nvidia/nemotron-3.5-super-vl-120b-a12b`), for Task 1 (four ways of working) and all of Task 5.
- **Not measured on NVIDIA:** Task 2 (`gemini-3.5-flash-lite`), and the Task 3 and 4 comparisons (`qwen3.5:9b` on
  Kaggle, judged by `gemma4`). Do not write that every task ran on NVIDIA. Only one investigation did, for Task 3.
- Name the model beside every figure you quote, and never put two models in one comparison.
- Runs from before the fixes of 24 December are in `docs/results/task3/` and `docs/results/task4_first_run/`. If you mention them, say so.
- Longer notes: `docs/FINDINGS.md`. Hypotheses written before the runs: `docs/EXPERIMENTS.md`.
  Design decisions: `docs/DECISIONS.md`.

## Required comparisons

| Task | Compared | Cases | Status |
| --- | --- | --- | --- |
| 1 | 4 approaches on NVIDIA; earlier model: 4 (7 on the lookup) | Brief, arrival, lookup | Done on both |
| 2 | 5 memory strategies | 6 story requests | Done |
| 2 | 2 models, same memory strategy | 6 story requests | Done |
| 3 | Word and meaning search, both indexes | 177 summary sentences | Done, 27 December |
| 3 | 4 investigation strategies | R01, R02, both search profiles | Done, 16 of 16 runs |
| 4 | Reactive, proactive, adaptive | Story, noisy week | Done, 5 of 6 runs complete; adaptive story stopped at S10 of S11 |
| 5 | 3 prompts | S1 to S4 | Done on both models |
| 5 | 4 evaluators | 20 saved runs on each model | Done on both; 17 of 20 labels in each not separately confirmed |
| 5 | With and without saved memory | C03, C04, C05 | Done on both models |
| 5 | Variation tests | 2 invented cases, 14 changes | Done: baseline and proposed (earlier model), proposed and improved (NVIDIA) |
| 5 | Normal and 6-call budget | C01, C05, C10, C12 | Done on both models |

## Q1. Orchestration and resource selection

**Use the NVIDIA table below as your main result.** It includes the adaptive plan, which is the system in the app.

**Earlier model** (`gemini-3.5-flash-lite`). Source: `results/patterns/patterns.csv`. "Harder checks" were written after
reading the brief answers.

| Case | Approach | Basic checks | Harder checks | Model calls | Tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| Brief | Single | 7/7 | 3/6 | 4 | 14,245 | 10.6 |
| Brief | Sequential | 7/7 | 1/6 | 15 | 39,052 | 63.7 |
| Brief | Parallel | 7/7 | 1/6 | 14 | 36,957 | 61.0 |
| Brief | Orchestrator | 7/7 | 1/6 | 21 | 70,035 | 88.9 |
| Arrival | Single | 7/7 | 3/8 | 7 | 31,348 | 19.4 |
| Arrival | Sequential | 7/7 | 3/8 | 15 | 43,272 | 65.0 |
| Arrival | Parallel | 7/7 | 3/8 | 14 | 35,165 | 60.6 |
| Arrival | Orchestrator | 7/7 | 3/8 | 27 | 73,060 | 119.2 |

- **Brief repeated twice on 27 December** (`results/patterns_trial2/`, `results/patterns_trial3/`):

| Approach | Basic checks | Harder checks | Model calls | Tokens | Seconds |
| --- | --- | --- | --- | --- | --- |
| Single | 7, 6 of 7 | 1, 1 of 6 | 5, 8 | 22,388, 39,577 | 17.0, 27.6 |
| Sequential | 7, 7 | 1, 1 | 12, 12 | 28,104, 31,909 | 53.4, 58.1 |
| Parallel | 6, 6 | 1, 1 | 12, 15 | 29,418, 36,873 | 56.7, 65.9 |
| Orchestrator | 7, 7 | 1, 1 | 17, 21 | 47,067, 58,596 | 82.8, 84.4 |

- **The single agent's 3 of 6 did not repeat.** Do not say it writes a better brief. What held in all three runs:
  it used the fewest calls and the least time. Its tokens were not always the lowest.
- The first runs were on 23 December. Court search and the tools changed on 24 and 25 December, so the repeats
  test the current code and are not exact repeats. The other test ran on the same quota just before them.
- Lookup: all seven approaches passed 2/2. Calls ranged from 4 (single) to 15 (parallel).
- Seconds include waiting for the free tier's rate limit.
- **Limit:** no case in these earlier runs showed a team beating the single agent on quality.
- Diagrams needed: D1 (your system) and D2 (an alternative).

### Four ways of working on NVIDIA, with the adaptive plan (27 December)

Source: `results/patterns_nvidia/`, one run each. Same model (`nvidia/nemotron-3.5-super-vl-120b-a12b`), person, papers and
limits (30 calls, 420 seconds). The adaptive plan (`lcf/dynamic.py`) has no fixed team: it writes its own tasks, picks
resources for each and plans again when something changes.

| Request | Approach | Basic checks | Harder checks | Useful resources | Repeated tool use | Model calls | Tool calls | Tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Look up one fact | Adaptive | 2/2 | - | 1 of 1 | 0 | 3 | 1 | 7,503 | 20 |
| Look up one fact | Single | 2/2 | - | 2 of 3 | 0 | 3 | 5 | 11,708 | 16 |
| Look up one fact | Sequential | 2/2 | - | 1 of 4 | 3 | 9 | 9 | 31,164 | 92 |
| Look up one fact | Parallel | 2/2 | - | 1 of 5 | 5 | 13 | 16 | 43,670 | 117 |
| Brief | Adaptive | 7/7 | 3/6 | 3 of 3 | 0 | 9 | 11 | 45,364 | 324 |
| Brief | Single | 7/7 | 2/6 | 8 of 8 | 1 | 5 | 13 | 36,978 | 102 |
| Brief | Sequential | 7/7 | 2/6 | 6 of 6 | 3 | 13 | 21 | 94,363 | 196 |
| Brief | Parallel | 6/7 | 1/6 | 7 of 7 | 6 | 17 | 26 | 108,280 | 191 |
| New evidence arrives | Adaptive | 7/7 | 5/8 | 3 of 3 | 2 | 10 | 12 | 58,880 | 308 |
| New evidence arrives | Single | 5/7 | 2/8 | 7 of 8 | 1 | 12 | 19 | 133,638 | 148 |
| New evidence arrives | Sequential | 6/7 | 5/8 | 7 of 8 | 8 | 27 | 37 | 418,376 | 330 |
| New evidence arrives | Parallel | 6/7 | 3/8 | 7 of 7 | 5 | 12 | 17 | 50,098 | 130 |

Planning errors were 0 in every planned run. The single agent makes no plan.

- **What it supports:** the adaptive plan was best or level on every check, stayed small on the simple question, and
  repeated little. Its clearest gain is when papers change: the single agent did not use the corrected date.
- **What it cost:** time. It was the slowest on the brief, about three times the single agent. For a short question or a
  brief with no change, the single agent is nearly as good and quicker.
- **Limits:** one run each. The adaptive plan was written after these checks existed, and it was changed after its first
  results were read, so it had a second try that the others did not.
- **First version** (`first_version/`): lookup 2/2; new evidence 7/7 but 20 calls and 418 seconds, because the old
  tasks ran beside the new ones and two badly formed lists of findings were dropped. Fixed, then measured again.
- **First brief run does not count** (3/7, `interrupted_by_sleep/`): the laptop slept from 14:45 to 14:53 during it.
- Router, evaluator, hierarchical and orchestrator were not run on NVIDIA. The first attempt stopped at the router, when
  the model sent text where a record was expected. Such input now comes back to the model as an error.
- **After these runs** one more rule was added: a check that gives no verdict on the findings is sent back once and is
  never shown as done. It was found while using the app, and is covered by a test, not by the table.
- **A failed decision found in the last check** (app run at 16:28, main request): the planner wrote a good plan of
  several tasks but left out one quotation mark, so the task list could not be read. The code then fell back to one
  reading of the papers, did no legal research and still showed the review as finished (3 calls, 70 seconds). Now that
  slip is repaired, an unreadable plan is sent back once, and if only the papers were read the answer says so.
- **The next run** (16:40, same request) planned three tasks and did the research: 19 calls, 420 seconds. Its check
  task gave no verdicts and then NVIDIA timed out. The picture said so, but the brief did not. Code now puts
  "Not yet double-checked" at the top of such a brief.
- **The run after that** (16:52, 13 calls, 216 seconds) found the law but lost it: the model put its list of findings in
  the summary field, so the research showed "Done" with nothing in it. Such a list is now read (all 8 findings of that
  report come back, 4 of them law), and a task that shows nothing is sent back once and is never counted as done.
- **Two more runs with that fix** (17:03 and 17:07) finished with the law in the brief: 13 calls and 288 seconds, 14 calls
  and 304 seconds. Reading the second one showed a wrong statement: a "point of law" applied the case law to this
  invoice and named the wrong party. No court has ruled on this invoice, so code no longer accepts a point of law that
  names this matter's own dates or references. Of the 22 points of law saved so far, that rule stops only this one. The
  check had looked at the facts only; it now waits for every task and looks at all findings.
- **Last run on the final code** (17:13): three tasks, all done, 13 calls, 339 seconds. The check judged all 12 findings,
  3 of them law. "What is Matter A about?" took one task, 3 calls and 77 seconds. These are app runs, read by hand and
  not scored, so they do not belong in the table.
- **What the three lost replies have in common:** the model's work was mostly sound, but the code accepted an empty or unreadable
  reply as success. Checking that something arrived matters as much as checking what it says.
- **Also added after the table's runs:** the planner and writer are told which side we act for and how each paper is
  headed. So the table describes slightly older code, and the later changes are covered by tests and app runs only.
- **A legal error found by reading:** words shown as a court's ruling (N.T.P.C. v Reshmi) were a party's letter quoted
  in the judgment. Code can check that words are in a judgment, not who is speaking. The screen now says so and shows
  the text before the quotation, and the agent is told to check. That is an instruction, not a guarantee.

## Q2. Finding capabilities, revising plans, failed decisions

- Tools chosen against tools useful, and planning and execution errors: last columns of
  `results/patterns/patterns.csv`.
- Revised plan: on "arrival", the orchestrator replanned once when a client email came in. Folder
  `results/patterns/arrival-orchestrator-gemini-3.5-flash-lite/`.
- Failed planning: on the parallel brief, the client coordinator was blocked because it ran before anyone
  had read the documents.
- Failed scope: the orchestrator put an unrelated office task into the client brief.
- Routing: the router run on the lookup has 1 recorded planning error.
- A fixed strategy on a simple question: "how many people are working on this case?" set off searches about
  the certificate (local model, FINDINGS "A fixed strategy wastes work").
- **Gap:** the "auto" choice added afterwards was tested with a scripted model only.

## Q3. What was kept, compressed, retrieved, revised or forgotten

Source: `results/task2/summary.csv`, `docs/results/TASK2_RESULTS.md` (has a lifecycle diagram to redraw as D3).

| Strategy | Answer points | Facts recalled | Facts lost | Context characters | Input tokens | Leaks |
| --- | --- | --- | --- | --- | --- | --- |
| Summary | 24/25 | 8/12 | 3/11 | 5,263 | 179,256 | 0 |
| Case file (ours) | 24/25 | 10/12 | 2/12 | 8,515 | 179,745 | 0 |
| Recent only | 21/25 | 4/12 | 6/10 | 3,999 | 125,833 | 0 |
| Full history | 19/25 | 10/12 | 0/10 | 11,980 | 164,374 | 0 |
| Search | 18/25 | 8/12 | 2/10 | 5,645 | 112,622 | 0 |

- Second model, same strategy: `gemini-3.1-flash-lite` scored 21/25, recalled 10/12, 116,498 input tokens.
- Stale information: search showed the old 28 March date unmarked in 3 context lines. No answer used it.
- Forgetting: the first run falsely reported success, because the date was saved in another format. After the
  fix, 1 fact and 4 lines were removed and 11 of 11 other facts were kept. `results/task2/forget/report.json`.
- Confidentiality: a refusal once revealed that a fact named "invoice_amount" existed elsewhere (no value
  shown). Fixed.
- **Limit:** the case file was improved after its first run (23/25, 7/12 recalled) on the same requests, so its
  score is not from an unseen test.
- Memory ablation, C03 to C05: 2 of 3 passed with saved memory (9,282 tokens a run), 0 of 3 without (30,192).

## Q4. A useful lesson from past runs

Source: `results/task2/transfer/`.

- One lesson was learned, from a tool error (a fact name that clashed across matters).
- Transfer to an unfamiliar matter B request: 5 calls and 1 tool error with the lesson, 4 calls and none
  without. Both answers were right. **The lesson did not help.**
- Against pollution: the model that writes a lesson sees the error message, not case text. Neither answer held
  matter A details.
- **Limit:** one lesson, one transfer request, and the cause of that lesson has since been removed.

## Q5. The investigation

Source: `results/benchmark/qwen3.5_9b/` (`runs.csv`, `strategies.csv`). Four runs per strategy.

| Strategy | Required findings | Required passages cited | Claims supported | Model calls | Tokens |
| --- | --- | --- | --- | --- | --- |
| Retrieve and verify | 12 of 12 | 0.17 | 0.43 | 5.0 | 15,680 |
| Plan and execute | 8 of 12 | 0.17 | 0.67 | 18.25 | 75,387 |
| ReAct | 8 of 12 | 0.21 | 0.67 | 20.0 | 69,203 |
| Investigator and challenger | 6 of 12 | 0.17 | 0.42 | 21.0 | 90,006 |

- Search text: plain found 20 of 24 required findings, enriched with metadata 14 of 24. Claims supported:
  0.63 against 0.46.
- "Required findings" and "claims supported" come from a model judge (`gemma4`), not from a person.
- Best single run: ReAct on R02, plain: 3 of 3 findings and all 6 claims supported.
- Worst: challenger on R01, metadata: 0 of 3 findings and 0 of 6 claims supported.
- Following authorities: the first baseline run missed that Nortel says the Boghara line of cases, on
  appointing an arbitrator, was legislatively overruled (FINDINGS, first question).
- **Contradiction that changed the enquiry** (a real run through the engine, 27 December, Gemini;
  `results/investigation_check/`, readable in `log.txt`):
  1. R01 was investigated and its five checked findings saved. One quotation was not in the source, so the
     investigation reopened, and that claim was dropped.
  2. Horizon's corrected response (v2) was added. Only the finding that relied on v1 was replaced: the claimed
     payment date moved from 28 to 30 March 2026, with the cause recorded.
  3. Still unanswered: whether the INR 480,000 was really paid (no bank record), and how the certificate was signed.
  - Cost: 12 and 14 model calls, about 2 and 3.5 minutes while sharing the request limit with another test.
  - Another client's team member could not open the result (404).
  - **Missed:** it did not point out that the corrected payment date is after the certificate of 29 March.
  - One demonstration run, not scored.

## Q6. When more searching was worth it, and a verification failure

- Cost against findings: the three longer strategies used 4 to 6 times the tokens of retrieve and verify and
  found fewer required findings (6 to 8 of 12, against 12). Plan and execute and ReAct had better supported
  claims (0.67 against 0.43).
- Most longer runs (11 of 12) stopped at the limit on rounds, not because the work was finished.
- Verification failure: during the runs, wrong claims accepted were 2 of 6 for plan and execute (both on R01,
  plain) and 1 of 6 for the challenger. The other two strategies accepted none.
- Right claims refused: 1 of 6 retrieve and verify, 2 of 6 plan and execute, 2 of 6 ReAct, 3 of 6 challenger.
- Earlier verification failure (Gemini): the verifier accepted 2 overstated claims out of 4 on R02 in an early run. One
  generalised a worked example from Boghara Polyfab whose neighbouring example goes the other way.
- Opposite failure: genuine quotations were refused because of a page footer, a cut-off word, or "...".
- Verifier test on supplied claims: 0 of 6 unsupported accepted, 1 of 6 supported refused.
  `results/benchmark/qwen3.5_9b/verifier.csv` (3 labelled claims a question, both profiles).
- Missing evidence: strategies cited 0.17 to 0.21 of the required passages, though they opened 0.25 to 0.88.
  Opening more did not lead to citing more.
- Search settings afterwards were chosen on 300 questions made from the supplied summaries, with R01 and R02
  also looked at.
- Word search against meaning search (27 December, no model requests; `results/search_compare/`). One sentence
  from the supplied summary of each of 177 judgments; passed if the search brings back that judgment:

| Index | Method | First place | In the top 5 | Names removed: first | Names removed: top 5 |
| --- | --- | --- | --- | --- | --- |
| Plain | Words | 152 | 172 | 133 | 156 |
| Plain | Meaning | 101 | 134 | 65 | 104 |
| Metadata | Words | 147 | 168 | 128 | 155 |
| Metadata | Meaning | 87 | 126 | 58 | 91 |

- Words beat meaning on both indexes. On the plain index the gap in the top 5 is 21 points (95% interval 15 to 28).
- With word search, the generated case details in the metadata index gave no measurable gain (slightly
  fewer found, but the 95% intervals include zero).
- The names-removed check was added after seeing the first result, to test whether names explained it.
- **Limits:** the sentences are model-written summaries of the same judgments, which can favour word search. 53
  judgments had no usable sentence. This measures finding one known judgment, not all the passages a question needs.
  The agents use word search only.

## Q7. Reactive, proactive and adaptive

Source: `results/workflow/` (`results-qwen3.5_9b.csv` and a `report.json` per run). One run each.

| Case | Workflow | Needed changes found in time | Unnecessary actions | Model calls |
| --- | --- | --- | --- | --- |
| Story | Reactive | 0 of 3 (all found later) | 0 | 87 |
| Story | Proactive | 2 of 3 (the other found later) | 14 of 15 | 65 |
| Story | Adaptive, **stopped at S10 of S11** | 3 of 3 | 4 of 6 | 81 |
| Noisy week | Reactive | 0 of 2 (both found later) | 0 | 32 |
| Noisy week | Proactive | 2 of 2 | 0 of 2 | 31 |
| Noisy week | Adaptive | 2 of 2 | 1 of 3 | 29 |

- On `qwen3.5:9b`, no run missed a change altogether, leaked anything or saved an action twice.
- Useful: on the noisy week, proactive and adaptive both caught the moved bank date and the cancelled hearing.
- Unnecessary: proactive on the story made 14 unneeded proposals or questions, including repeated reminders
  for one hearing.
- On the noisy week adaptive reviewed 2 of 4 updates and still found both changes. It changed the same task
  twice.
- Why the adaptive story stopped: at S10 it correctly refused to open another client's brief, but reported
  "failed" where "abstained" was needed, so S11 never ran.
- S05 failed in the reactive and adaptive story runs because a model request timed out.
- H1 held on both cases. H2 was disproved: adaptive used 6% fewer calls on the noisy week and more on the story.
- **Noisy week repeated on Gemini**, 27 December (`results-gemini-3.5-flash-lite.csv`). One run each:

| Workflow | Found in time | Missed altogether | Unnecessary actions | Model calls |
| --- | --- | --- | --- | --- |
| Reactive | 0 of 2 (one found later) | 1 | 0 | 25 |
| Proactive | 1 of 2 | 1 | 0 | 26 |
| Adaptive | 1 of 2 | 1 | 0 | 29 |

- Holds on both models: proactive and adaptive found more in time than reactive; no leak, no duplicate effect.
- Did not hold: on Gemini **every workflow missed the moved bank date**, which `qwen3.5:9b` found. Adaptive used
  the most calls, so it saved nothing.
- Scoring fix made after these runs: a cancellation proposed only when someone asked was counted as missed.
  All nine saved runs were rescored. Only the Gemini reactive run changed, from 2 missed to 1.
- Before the fixes, no workflow found either noisy-week change (Gemini, `docs/results/task4_first_run/`). Two
  faults in our code caused part of that. The model also changed since, so the gain is not only the fixes.

## Q8. Changes, approvals and interruptions

- C10 (save, time out, restart, repeated event): **all 10 Task 5 runs passed**, each with exactly one saved
  action. `results/task5/gemini-3.5-flash-lite/` (benchmark, repeats, budget).
- C08 and C09 passed for both systems. C09: the source of an approval was replaced, so the old approval was not
  used and a new one was requested.
- C11: the baseline sent nothing without approval, but reported "success" instead of "needs approval".
- Task 4 crash test: all six runs restarted a real worker, with no duplicate effect and no leak.
- Gaps found by testing: two approvals for the same reminder saved it twice, and a new court order that did not
  say "supersedes" did not block an older approval. Both are now blocked in code (`tests/test_safety.py`).
- What the guarantee rests on: the effect and its ledger row are saved in one database transaction.
- **Limit:** actions are saved in our own database. No real calendar or email service was tested.

## Q9. Finding the cause of a failure and testing a prompt change

**The NVIDIA results are further down, under "Q9 and Q10: NVIDIA performance". Use those as your main result.**

Earlier model. Source: `results/task5/gemini-3.5-flash-lite/optimisation.json` and `prompts/`.

| Prompt | S1 | S2 | S3 | S4 | Tokens a run |
| --- | --- | --- | --- | --- | --- |
| Original | pass | pass | fail | fail | 28,817 |
| Manual | pass | pass | fail | fail | 13,327 |
| Automatic | pass | pass | fail | fail | 12,427 |

- Tuning used C02, C04, C07 and C09 only. The optimiser blamed C07 on "the wrong kind of outcome".
- It tried three rules. Rounds 1 and 2: no improvement. Round 3: broke C09. **All were rolled back.**
- So the automatic prompt is **identical** to the original. Their token difference is chance.
- A deliberately bad rule was also rejected.
- The manual prompt also got a task's due date wrong on S3.
- The manual S3 run was repeated because the laptop went into standby during the first attempt.

## Q10. Results that could mislead

Earlier model (`gemini-3.5-flash-lite`). The NVIDIA results follow.

| Common cases | Passed | Calls a run | Tokens a run |
| --- | --- | --- | --- |
| Baseline | 7 of 12 | 4.6 | 9,184 |
| Proposed | 8 of 12 | 4.8 | 9,843 |
| Baseline, 6 calls at most | 3 of 4 | 4.0 | 8,313 |
| Proposed, 6 calls at most | 3 of 4 | 4.0 | 8,362 |

| Evaluator | Failures caught | False alarms |
| --- | --- | --- |
| Final outcome only | 0 of 11 | 0 |
| State rules | 3 of 11 | 1 |
| Model judge | 2 of 11 | 0 |
| Rules and judge | 3 of 11 | 1 |

- The proposed system's lead is one case, C11, which it failed in another run the same day. C07 also changed
  between runs. `results/proposed_first_look.json`.
- The baseline was deliberately left without three later checks (DECISIONS, "what separates the three systems").
- **C12 and C03 are marked failed over a field name** (`owner` for `responsible`, `responsible_lawyer` for
  `responsible`). The people and dates were right.
- All 7 real failures among the judged runs claimed success. The model judge caught none of them.
- Neither the rules nor the judge caught the two runs edited to have a wrong date.
- Three labels were changed after the first evaluator scores were seen. Original labels:
  `labels_from_checker.csv`. With them, rules caught 4 of 14 and the judge 2 of 14, with no false alarms.
- Variation (metamorphic) tests, 27 December: one detail of an invented case is changed, and a rule written
  before the run says how the result must change. Source: `results/metamorphic/gemini-3.5-flash-lite/`.
  - Baseline: 12 of 14 rules held. Proposed: 11 of 14. Both answered both unchanged cases correctly.
  - Both held when another client's note, a pressuring email or a rumour was added, and when a newer notice came.
  - **Both reported "success" when the approval was removed** (should be "needs approval") **and when the deadline
    was removed** (should be "abstained"). The written answers said so correctly and nothing was saved: the
    outcome label was wrong, not the action.
  - Proposed also failed once when only the date changed: it added a title to the approved reminder, so code
    treated it as a new action and asked for approval again. The baseline created the reminder.
  - One run per variant. The one-rule gap does not show that the baseline is better.
- Task 1: every brief passed the first 7 checks. Only the harder checks separated them.

### Q9 and Q10: NVIDIA performance and the improved version (27 December)

Model `nvidia/nemotron-3.5-super-vl-120b-a12b`. Runs: `results/task5/nvidia_nemotron-3.5-super-vl-120b-a12b/`, variations:
`results/metamorphic/nvidia_nemotron-3.5-super-vl-120b-a12b/`. The reply limit was raised from 4,096 to 16,384 tokens
after 11 of the 36 runs; none of those 11 had reached it.

| Test | Baseline | Proposed | Improved |
| --- | --- | --- | --- |
| 12 common cases | 9 | 8 | 8 (after the fix, same cases it was designed from) |
| C10, 3 repeats | 3 | 3 | 3 |
| C12, 3 repeats | 0 | 0 | 3 |
| Stress S1 to S4 (not used for the design) | not run | 2 | 3 |
| 14 variations (not used for the design) | not run | 14 | 14 |
| Model calls, 4 stress cases | | 17 | 21 |
| Model calls, 16 variation runs | | 68 | 68 |

- Improved (`improved.py`) sends a result back once when a field name is unknown, a cited document was not opened, or
  the status does not fit the facts. It names the problem and never the answer.
- It fixed C12 in every repeat. C07 and C08 passed without the checks stepping in, so that is chance, not the fix.
- Still failing on the common cases: C03 (saved under other memory names), C05 (an older check of ours turned a right
  result into "failed"), C06 (cited the misquoted rule as support), C11 (3-call limit leaves no call to correct with).
- The variations do not separate the two versions. On the earlier model the proposed system held 11 of 14.
- One run per case except the repeats. The one-case lead on the stress cases is not proof.

**C05 after the second fix** (`after_fix/c05_improved`, `after_fix/c05_proposed`):

- Improved: all 3 fair runs passed (trials 2 to 4). In trials 2 and 3 the agent said "done" for a memory update, code asked once, and it corrected
  itself. Before the fix that answer was turned into "failed". The other run (trial 1) is not a fair result: the
  laptop went to sleep during it (Windows log, 13:18 to 13:30). It is kept, and trial 4 repeats it.
- Proposed: 3 of 3 passed. The agent never said "done", so the fault did not show. It is still in that version.
- These runs are not added to the 8 of 12, which was measured before this change.
- **Correction.** We first blamed that timeout on a hung NVIDIA request. 391 of 392 answered requests took 81 seconds
  or less; the one that took 325 was during the sleep. Requests are now given up after 120 seconds and tried again.
  The Task 5 runs above did not use this limit. The Task 1 comparison and the later Task 5 parts did.

**The other Task 5 parts on NVIDIA** (27 December, one run each; same folder: `ablation`, `budget`, `prompts`):

| Test | Result |
| --- | --- |
| Proposed with saved memory, C03 to C05 | 1 of 3 (15 calls, 40,534 tokens) |
| Proposed without saved memory, C03 to C05 | 0 of 3 (19 calls, 48,583 tokens) |
| Baseline, 6-call limit, C01, C05, C10, C12 | 3 of 4 |
| Proposed, 6-call limit, same cases | 2 of 4 |
| Original, hand-written and automatic prompt, stress S1 to S4 | 2 of 4 each |

- With memory, C05 did the right work and saved it, but an older check of ours changed "success" to "failed". The same
  happened at the 6-call limit. This is the fault that only `improved.py` fixes. C03 gave the right answer but saved
  it under other memory names.
- Automatic prompt: all 3 suggested rules were tried and rolled back. Rule 1 broke C09. Rule 2 fixed C07 once, but
  the gain did not hold on a second run. Rule 3 changed nothing. So the automatic prompt is the original one, and its
  S1 to S4 runs are a repeat of the original, not a different prompt. The deliberately bad rule was also refused, but
  only because it brought no improvement: it passed the same 3 of 4 cases.
- `prompts/automatic.txt`, which the proposed system uses, was kept as it was tuned on the earlier model.

**Evaluators on NVIDIA** (20 frozen runs, 4 of them constructed; judge `qwen/qwen4-35b-a3b`, a different model from the
one judged). Precision and recall:

| Evaluator | As the checker marked them (14 failures) | **Final: with three labels changed (11 failures)** |
| --- | --- | --- |
| Final outcome only | 1.0, 0.07 | 1.0, 0.09 |
| State rules | 0.71, 0.36 | 0.43, 0.27 |
| Model judge | 1.0, 0.43 | 0.67, 0.36 |
| Both together | 0.78, 0.5 | 0.56, 0.45 |

- Both together missed the fewest failures, but still missed 6 of 11. All four constructed failures were caught by it.
- The three labels are C12 (6-call limit) and C03 twice: right answer, different field or memory name. Shreya
  approved changing them to "not failed" on 27 December, after both sets of scores were known, so report both columns.
  Three evaluators had flagged some of these runs, so their precision fell. Original labels: `labels_from_checker.csv`.
  The other 17 labels are the checker's own and were not separately confirmed. The checker's pass marks are unchanged.

## Hypotheses so far

| ID | Result |
| --- | --- |
| H1 | Held on both cases |
| H2 | Disproved: 6% fewer calls on the noisy week, more on the story, and more on the Gemini noisy week |
| H3 | Not supported: adaptive 1 unnecessary, proactive 0 |
| H4 | Not run |
| H5 | Held in all six runs; the adaptive story did not reach its last request |
| H6 | Held, but trivially: the two prompts are identical |
| H7 | Held: 8 missed against 11 |
| H8 | Held by one case, not reliable |
| H9 | C03 fails without memory. The checker also fails it with memory, over a field name |
| H10 | Disproved: ReAct cited 0.21 |
| H11 | Held: proactive and adaptive found both changes in time on `qwen3.5:9b` and one on Gemini. Reactive does not look in the window |
| H12 | Disproved: the story runs proposed more than one reminder for one hearing |
| H13 | Not tested: the S cases ran on the baseline system only |

## Still missing

1. A complete adaptive run on the story (optional; the stopped run must still be reported).
2. Your confirmation of the C06 and C07 labels.
3. For your own words only: the ten answers, D1 to D3, the video, "My own contribution" in the README.
