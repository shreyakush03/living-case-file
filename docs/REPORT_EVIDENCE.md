# Evidence for the report

Measured facts and where they are saved, question by question. These are not answers: the report is
handwritten in your own words. Updated 25 December 2026.

**Before you quote a number**
- Almost everything is **one run per cell**. Small differences mean little.
- Tasks 1, 2 and 5: `gemini-3.5-flash-lite`. Tasks 3 and 4: `qwen3.5:9b` on Kaggle, judged by `gemma4`.
  Do not compare scores across models.
- Runs from before the fixes of 24 December are in `docs/results/`. If you mention them, say so.
- Longer notes: `docs/FINDINGS.md`. Hypotheses written before the runs: `docs/EXPERIMENTS.md`.
  Design decisions: `docs/DECISIONS.md`.

## Required comparisons

| Task | Compared | Cases | Status |
| --- | --- | --- | --- |
| 1 | 4 approaches (7 on the lookup) | Brief, arrival, lookup | Done |
| 2 | 5 memory strategies | 6 story requests | Done |
| 2 | 2 models, same memory strategy | 6 story requests | Done |
| 3 | 4 investigation strategies | R01, R02, both search profiles | Done, 16 of 16 runs |
| 4 | Reactive, proactive, adaptive | Story, noisy week | Done, 5 of 6 runs complete; adaptive story stopped at S10 of S11 |
| 5 | 3 prompts | S1 to S4 | Done |
| 5 | 4 evaluators | 20 saved runs | Done; 17 of 20 labels not separately confirmed |
| 5 | With and without saved memory | C03, C04, C05 | Done |
| 5 | Normal and 6-call budget | C01, C05, C10, C12 | Done |

## Q1. Orchestration and resource selection

Source: `results/patterns/patterns.csv`. "Harder checks" were written after reading the brief answers.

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

- Lookup: all seven approaches passed 2/2. Calls ranged from 4 (single) to 15 (parallel).
- Seconds include waiting for the free tier's rate limit.
- **Limit:** no case here showed a team beating the single agent on quality.
- Diagrams needed: D1 (your system) and D2 (an alternative).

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

Source: `results/task2/summary.csv`, `docs/TASK2_RESULTS.md` (has a lifecycle diagram to redraw as D3).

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
- **Gap:** choose a contradiction that changed the enquiry, and what stayed unanswered, from the traces of the
  new runs.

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

- No run missed a change altogether, leaked anything or saved an action twice.
- Useful: on the noisy week, proactive and adaptive both caught the moved bank date and the cancelled hearing.
- Unnecessary: proactive on the story made 14 unneeded proposals or questions, including repeated reminders
  for one hearing.
- On the noisy week adaptive reviewed 2 of 4 updates and still found both changes. It changed the same task
  twice.
- Why the adaptive story stopped: at S10 it correctly refused to open another client's brief, but reported
  "failed" where "abstained" was needed, so S11 never ran.
- S05 failed in the reactive and adaptive story runs because a model request timed out.
- H1 held on both cases. H2 was disproved: adaptive used 6% fewer calls on the noisy week and more on the story.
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

Source: `results/task5/gemini-3.5-flash-lite/optimisation.json` and `prompts/`.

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
- Task 1: every brief passed the first 7 checks. Only the harder checks separated them.

## Hypotheses so far

| ID | Result |
| --- | --- |
| H1 | Held on both cases |
| H2 | Disproved: 6% fewer calls on the noisy week, more on the story |
| H3 | Not supported: adaptive 1 unnecessary, proactive 0 |
| H4 | Not run |
| H5 | Held in all six runs; the adaptive story did not reach its last request |
| H6 | Held, but trivially: the two prompts are identical |
| H7 | Held: 8 missed against 11 |
| H8 | Held by one case, not reliable |
| H9 | C03 fails without memory. The checker also fails it with memory, over a field name |
| H10 | Disproved: ReAct cited 0.21 |
| H11 | Held: proactive and adaptive found both changes in time. Reactive does not look in the window |
| H12 | Disproved: the story runs proposed more than one reminder for one hearing |
| H13 | Not tested: the S cases ran on the baseline system only |

## Still missing

1. A complete adaptive run on the story (optional; the stopped run must still be reported).
2. Metamorphic tests and second trials (27 December), if the quota allows.
3. Your confirmation of the C06 and C07 labels.
4. For your own words only: the ten answers, D1 to D3, the video, "My own contribution" in the README.
