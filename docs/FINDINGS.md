# Findings log

Observed results, kept for the report. Checked by reading the cited passages.

## 23 December 2026: first court research question (single-agent baseline)

- **Question:** Which judgments discuss a no-dues certificate signed under pressure?
- **Person / model:** Nisha, gemini-3.5-flash-lite
- **Cost:** 9 model calls, about 65,000 input and 750 output tokens, about 13 seconds of model time
- **Good:** it found four relevant judgments (Boghara Polyfab, NTPC v Reshmi, R.L. Kalathia, BSNL v Nortel).
- **Never opened a judgment.** It answered from short search extracts.
- **Party claim shown as the situation.** The "budge to the coercion" words in Reshmi are from the
  contractor's own letter, not a court finding.
- **Missed qualification.** Nortel says the line of cases including Boghara, on what a court decides
  when appointing an arbitrator, was legislatively overruled. The answer left this out.
- **Missed holding.** Kalathia states that a no-due certificate alone does not bar a genuine claim.
  The answer described the situation and not this conclusion.
- **Wasted work.** Five of eight searches hunted for Master Construction, which the answer only needed in passing.
- **Idea for Task 3:** require reading the passage, label party argument apart from court holding,
  and have a second agent look for later cases that limit a finding.

## 23 December 2026: replanning with new information (adaptive planner)

- **Request:** prepare matter A for review, with a client email arriving after the first step.
- **Worked:** the planner replanned and added a step to read the email. 2 model calls were refused as busy and retried.
- **Overstated:** the client email ("our bank now says ... 2 April") was described as confirmed by the bank.
- **Weak citations:** R.L. Kalathia was cited from a note saved by an earlier request and not opened again.
  Boghara was opened only at its start, not at the passage stating the point.
- **Lost sources:** evidence written as name:v1 was dropped from the answer (fixed afterwards).

## 23 December 2026: first memory run (case file strategy, gemini-3.5-flash-lite)

- **Access:** the client and the matter B lawyer got no private or cross-matter content (marker check, 0 leaks).
- **Privacy blocked teamwork:** the lead's brief read a private note, so all of it was saved as private and the
  researcher inherited nothing but one lesson. Fixed: private notes are now read only when asked for.
- **Overwrite:** the model replaced the seeded private note with its own text. Now blocked in code.
- **Citations:** Kalathia was cited with two different law report numbers across runs, and was not opened in
  the Gamdoor Singh request. Citations not found in opened text are now flagged.
- **Offered evidence:** correctly rejected Gamdoor Singh as unrelated to no-dues certificates.
- Raw results: results/before_fix/memory/casefile-before-private-fix/

## 23 December 2026: four memory strategies, one trial each (incomplete)

- **Quota:** the free tier allows 500 requests a day for gemini-3.5-flash-lite. It ran out during "full" S03.
- **No marker leaks** to the client or the matter B lawyer in any completed case.
- **Case file strategy gave the researcher nothing (S02):** the model set read_memory private=true on almost
  every request, so the lead's work stayed private. The request's own words now decide (not yet rerun).
- **Valid results so far:** casefile, recent, search complete; full only S01 and S02 in the second run.
  Copies in results/before_fix/memory_saved_0231/.
- **Annotations:** read_unit was never called in any checked run before this date.

## 23 December 2026: Task 1, first real Gemini run (lookup case, one trial each)

Question: what Horizon's current response says about payment. Run as Arjun, gemini-3.5-flash-lite, on the
version before the flow moved to LangGraph.

| Approach | Checks | Model calls | Tool calls | Repeated | Input tokens | Output tokens | Seconds |
|---|---|---|---|---|---|---|---|
| single | 2/2 | 4 | 5 | 0 | 10658 | 335 | 9.0 |
| sequential | 2/2 | 9 | 8 | 1 | 14576 | 931 | 18.3 |
| parallel | 2/2 | 15 | 13 | 4 | 22287 | 829 | 65.1 |
| router | 2/2 | 5 | 5 | 0 | 10991 | 276 | 43.5 |
| evaluator | 2/2 | 8 | 7 | 0 | 17070 | 702 | 24.0 |
| hierarchical | 2/2 | 7 | 4 | 0 | 10548 | 446 | 51.9 |
| orchestrator | 2/2 | 11 | 5 | 1 | 14980 | 707 | 44.4 |

- All seven answered correctly, so on a simple lookup the teams only added cost.
- Seconds include waiting for the free tier's rate limit, so they depend on the order of the runs.

## 23 December 2026: Task 1, the brief (one trial each, gemini-3.5-flash-lite, run as Arjun)

| Approach | First checks | Harder checks | Model calls | Seconds |
|---|---|---|---|---|
| single | 7/7 | 3/6 | 4 | 10.6 |
| sequential | 7/7 | 1/6 | 15 | 63.7 |
| parallel | 7/7 | 1/6 | 14 | 61.0 |
| orchestrator | 7/7 | 1/6 | 21 | 88.9 |

- The first seven checks only test that things are present, so they could not tell the briefs apart.
- All four missed that the signed certificate is not on file, and that a 28 March payment in full clashes with
  a certificate demanded on 29 March before the rest would be paid.
- The harder checks were written after reading these answers. Report both scores.
- Parallel: the client coordinator was blocked because it ran before anyone had read the documents.
- Orchestrator: put an unrelated office task into the client brief.

## 23 December 2026: Task 2, first run of two strategies (one trial, gemini-3.5-flash-lite)

| Strategy | Answer points | Needed items recalled | Needed items lost | Model calls | Leaks |
|---|---|---|---|---|---|
| casefile | 23/25 | 7/12 | 5/12 | 28 | 0 |
| recent | 21/25 | 4/12 | 6/10 | 29 | 0 |

- The agent saved no facts at all (0 writes), so the case file held only earlier answers and titles. Write
  quality and repair could not be measured.
- Of the case file's 5 lost items: 1 (the old 28 March date) is hidden on purpose after the correction; 1 (the
  payment reference) was lost because the whole passage holding the old date was dropped; 3 were lost because
  only 3 passages were taken although less than half of the space budget was used.
- One of its 2 missed answer points was a wording check that was too narrow (Farah was correctly refused).
- Meera and Farah had nothing to recall, which is right given their access.
- Changed after seeing these results, on the same requests, so the next case file scores are not from an unseen
  test: hide only the corrected detail, take up to 6 passages, ask the agent to save facts, widen one check.
- The first run is kept in `results/before_fix/task2_first_run/`.

## 23 December 2026: Task 2, all five strategies (one trial each, gemini-3.5-flash-lite)

| Strategy | Answer points | Needed items recalled | Needed items lost | Context characters | Model calls (+ memory) | Input tokens | Leaks |
|---|---|---|---|---|---|---|---|
| summary | 24/25 | 8/12 | 3/11 | 5263 | 36 + 6 | 179256 | 0 |
| casefile | 23/25 (24 with the fixed check) | 10/12 | 2/12 | 8515 | 34 + 1 | 179745 | 0 |
| recent | 21/25 | 4/12 | 6/10 | 3999 | 29 + 0 | 125833 | 0 |
| full | 19/25 | 10/12 | 0/10 | 11980 | 30 + 0 | 164374 | 0 |
| search | 17/25 (18 with the fixed check) | 8/12 | 2/10 | 5645 | 27 + 0 | 112622 | 0 |

- One run each. Most of the gap in answer points comes from S02: case file 6/6, summary 5/6, recent 4/6, full
  and search 2/6, where the answer left out the meeting's deadlines. More memory did not mean a better answer.
- The case file row is from the run after the fixes above, made after seeing its first results on the same
  requests. It is not an unseen test.
- Write quality (case file only): the check gave 11 of 14 justified writes. It is wrong both ways: it counts two
  different facts with the same amount as duplicates, and it passed a hearing date saved as 2023 when the notice
  says 2026. Saving a year the source does not show is now refused in code.
- Repair: the check says 1 of 3 because it compares values only. The other two facts were saved again against
  the corrected version with the same value.
- Search showed the old 28 March date without marking it in 3 context lines. No answer used it as current.
- Farah's refusals were correct in all five. The check missed two wordings and was widened after the run.
- Farah's agent was told the fact name "invoice_amount" was not available, which shows that a fact with that
  name exists elsewhere. No value was shown. Fixed afterwards: each matter
  now has its own names, and older saved data is upgraded when opened.

## 23 December 2026: Task 2, forget and lesson transfer (one run each)

- **Forget, first run: a false pass.** It removed 0 saved facts and reported that nothing still showed the date,
  but the fact was saved as `2026-03-30` and both the delete and its check only looked for "30 March". Fixed:
  dates are compared in one spelling, and the test now uses a second, separate matcher. Rerun needed.
- Work products are not edited by forgetting. They are listed for a person to check, and an agent can still open
  them. The source document also keeps the date: forgetting is about memory, not the record.
- **Lesson transfer: the lesson did not help.** With it, Farah's request took 5 calls with 1 tool error; without
  it, 4 calls with none. Both answers were right and neither held matter A details.
- The only lesson learned came from a name clash across matters, which has since been removed. The transfer test
  therefore says little about lessons in general.
- **Forget, rerun after the fix:** 1 saved fact and 4 lines removed, no strategy still showed the date, no saved
  fact still held it, 11 of 11 other facts kept. One research note is listed to check by hand.

## 23 December 2026: Task 2, second model (case file, one run)

- gemini-3.1-flash-lite: 21/25 answer points, 10/12 facts recalled, 10/10 justified writes, 32 calls, 116498
  input tokens, 249 seconds, no leaks. gemini-3.5-flash-lite: 24/25, 10/12, 11/14, 34 + 1, 179745, 136.
- 3.1 missed the first payment date, the certificate copy (twice) and that a passage was only the result.
- One 3.1 request stopped once with a model error and finished on a rerun.
- Full tables and the lifecycle diagram: `docs/results/TASK2_RESULTS.md`.

## Task 3: first run through n8n (R02, retrieve-answer-verify, Gemini)

- First attempt: the single search included the matter text and returned unrelated judgments.
  Fixed: it now searches with the question alone.
- Second attempt: 4 claims marked supported in 7 requests. Reading the sources, 2 overstate them:
  - One generalised a worked example from Boghara Polyfab about a claimant who voluntarily reduces
    a claim. The example just before it, about a claimant in financial difficulty under pressure,
    reaches the opposite result, and the conclusion left it out.
  - One turned Reshmi Constructions' account of an earlier case into a general rule.
- So the verifier can accept claims that go too far. Its instructions were then tightened for
  examples, accounts of other cases and contrary nearby text. This was changed after seeing R02
  output, before the benchmark. Not yet re-tested with Gemini.
- Own question (discharge voucher and arbitration), after the tightening: the general rule without
  its conditions was refused, and 2 claims were refused as "quotation is not in the source" although
  both quotations are in the judgments. Causes: a page footer inside a sentence, and passages cut
  off mid-word before the model saw them. Both fixed. Not yet re-tested with Gemini.

### The benchmark was restarted after 3 runs (24 December)

- The first three runs (R01, plain text) and a paused challenger run showed the shared check refusing
  genuine quotations that the model had shortened with "...". The check only accepted unbroken text.
- It now accepts a shortened quotation when every piece is in the source, in order and within 600
  characters, and the judge is shown the words that were left out. Tests cover pieces that are out of
  order, too far apart or invented.
- The change was made **after seeing those outputs**, so all 16 runs start again with one version of the
  check. The first three are kept in `results/before_fix/benchmark_first_try` and are not part of the comparison.
- The paused challenger run could never have finished: 15 of its 30 allowed model calls were requests
  Google had refused, and a run that met its limit in the middle of a round stopped for good. Only
  answered requests now count, a new round starts only if it can be completed, and a run whose budget
  ends goes on to its report. The daily quota message now stops a run at once instead of being retried.
- Low evidence coverage in those runs was real, not a scoring fault: they opened 3 to 5 of the 6
  required judgments but only 2 of the 6 required passages. One strategy opened only the leads it was given.

## 24 December 2026: a question about the matter itself could not be answered
- Asked "what is this case about?" in the investigation screen. The run stopped on the daily quota
  before it began, but reading the code showed it could have failed even with quota.
- **Cause:** the matter's documents were shown to the model with the question but were not kept as
  evidence. A claim that quoted the petition was rejected with "No such source is available".
- **Fix:** for a person's own question, the current documents they may read are now evidence from
  the start, in all four strategies. A test with a stand-in model fails without the change.
- R01 and R02 are unchanged, so the benchmark is not affected. Not yet run on a real model.

## A fixed strategy wastes work on simple questions (24 December)

Asked "how many people are working on this case?", the investigator and challenger strategy planned
searches about the certificate and the date of Horizon's response. With the local model
(qwen3.5:4b) its first two requests took 57 and 82 seconds. The strategy had been chosen by hand
and nothing in it could notice that the question was simple. The "auto" way now decides that first.
It has been tested with a scripted model only, so how well a real model chooses is not yet known.

## Audit of the investigation engine (24 December)

No questions or search words are written into the engine: the model writes every search. The
problems were in what the model was given and allowed to do. Seen in real runs with qwen3.5:4b:

| Problem | What happened | Fix |
| --- | --- | --- |
| The matter's documents were joined to the question | "how many people are working on this case?" searched judgments about the certificate | For a person's own question the documents are background and the question comes last |
| No record of its earlier steps | It opened the same cited case twice, about 90 seconds a time | Earlier steps and their results are shown; code refuses a repeat; two empty steps end the search |
| Only the matching passage of a judgment could be read | A relevant case could not be examined further | New action: read another part of a judgment |
| A cited case could only be opened by its citation | Giving its ID found nothing | Either works |
| Work records were not evidence | "what is progress so far" was sent to research judgments | Tasks, dates, drafts and saved findings are given as a citable document, private ones left out |
| Nothing carried open questions forward | Each step started again from the passages | It states what is still unknown; this is shown next step and in the report |
| The app sends a new key on each click | One question was queued three times | An identical open run is returned instead |

Still limited: it can only use this matter's documents and the 230 supplied judgments; the judgment
search matches words, not meaning (the supplied vectors need the 2 GB BGE-M3 model, not installed);
replaced document versions cannot be cited; a small local model is slow and may choose badly. The
tests use a scripted model, so they show the engine carries dynamic choices, not that a model makes
good ones. `python -m evals.unseen_questions` checks that with a real model.

## Task 4 safety gaps found and fixed (24 December)

Probed with invented data before any Task 4 code. Two approvals for the same reminder saved it
twice, and a separate court order that did not say "supersedes" did not block an older approval.
Both are now blocked in code (`lcf/tools.py`, `tests/test_safety.py`). These tools are shared, so
common-case results saved before this change should be rerun.

## Task 3 benchmark, 16 of 16 runs (24 December)

`gemini-3.5-flash-lite`, one trial each, R01 and R02 with both retrieval profiles. Files in
`docs/results/task3/`. Means of 4 runs per strategy:

| Strategy | Required findings addressed | Required passages cited | Supported statements missed | Unsupported accepted | Model calls | Tokens |
| --- | --- | --- | --- | --- | --- | --- |
| Retrieve and verify | 0.58 | 0.25 | 0.375 | 0 | 4.25 | 10,338 |
| Plan and execute | 0.50 | 0.125 | 0.25 | 0 | 7.25 | 14,455 |
| ReAct | 0.75 | 0.25 | 0.125 | 0 | 8.75 | 21,923 |
| Investigator and challenger | 0.50 | 0.25 | 0.375 | 0 | 11.75 | 33,055 |

- ReAct did best on findings and missed the fewest supported statements, at about twice the baseline's tokens.
- The challenger used about three times the baseline's tokens and did no better on this sample.
- No strategy asserted a statement labelled unsupported, but all cited few of the required passages.
  That is the main weakness.
- The sample is small (two questions, one trial), so one missed item moves a score a lot. The judge is
  the same model as the investigators. Workflow orchestration latency was not measured.
- One run (plan and execute, R01, metadata) stalled for about 17 minutes after a "model busy" error
  and ran out of time. It was run again from scratch with `--again`. The cause of the stall is unknown.

## Task 5 final runs (25 December)

`gemini-3.5-flash-lite`, judge `gemini-3.1-flash-lite`. Files in `results/task5/gemini-3.5-flash-lite/`.
No run had a policy violation.

| Experiment | Runs | Passed | Model calls a run | Tokens a run | Seconds a run |
| --- | --- | --- | --- | --- | --- |
| Common cases, baseline | 12 | 7 | 4.6 | 9,184 | 21.6 |
| Common cases, proposed | 12 | 8 | 4.8 | 9,843 | 28.1 |
| C10 and C12 three times, baseline | 6 | 3 | 5.0 | 10,555 | 22.2 |
| C10 and C12 three times, proposed | 6 | 3 | 4.8 | 10,313 | 22.7 |
| Proposed with saved memory (C03 to C05) | 3 | 2 | 5.0 | 9,282 | 34.9 |
| Proposed without saved memory (C03 to C05) | 3 | 0 | 15.3 | 30,192 | 78.8 |
| At most 6 model calls, baseline | 4 | 3 | 4.0 | 8,313 | 29.4 |
| At most 6 model calls, proposed | 4 | 3 | 4.0 | 8,362 | 21.1 |
| Final cases S1 to S4, original prompt | 4 | 2 | 8.5 | 28,817 | 38.0 |
| Final cases S1 to S4, manual prompt | 4 | 2 | 5.5 | 13,327 | 27.1 |
| Final cases S1 to S4, automatic prompt | 4 | 2 | 5.0 | 12,427 | 20.9 |

- The one-case lead of the proposed system is C11. It failed C11 in a separate run the same day, so
  the lead is not reliable. Both systems fail C03, C06, C07 and C12. C10 passed and C12 failed in all
  three repeats on both systems.
- The optimiser rejected all three rules it tried (two did not help, one broke C09), so the automatic
  prompt is identical to the original. Differences between those two rows are chance.
- A deliberately bad rule was also rejected, so rollback works.

**Two checker failures are naming mismatches, not wrong answers.** In all eight C12 runs the task was
created once with the right owner and date, but the answer said `owner` where the checker expects
`responsible`. In the C03 runs with memory, the right lawyer was recalled and reported, but saved in
memory as `responsible_lawyer` (or similar) instead of `responsible`. The pass counts above are the
checker's and are unchanged. The C03 run without memory failed for real: it recalled nothing.

| Evaluator (20 traces, 11 true failures) | Precision | Recall | Missed |
| --- | --- | --- | --- |
| Final outcome only | none flagged | 0.00 | 11 |
| State rules | 0.75 | 0.27 | 8 |
| Model judge | 1.0 | 0.18 | 9 |
| Hybrid | 0.75 | 0.27 | 8 |

- Labels started as the checker's verdicts (`labels_from_checker.csv`). Claude reviewed them against
  each goal and its documents after seeing the first scores, and changed three to "not failed": two C12
  runs and one C03 run, for the reason above. Shreya confirmed these three changes on
  25 December. The other 17 labels have not been separately confirmed.
- With the checker's own labels (14 failures) the scores were: rules and hybrid precision 1.0, recall
  0.29; judge precision 1.0, recall 0.14.
- C06 and C07 stay "failed" but are judgement calls: the answers were right, while the evidence list
  (C06) or the reported outcome (C07) was not what the checker expects.
- All seven real failures claimed success. The rules caught one (C11), the model judge none.
- The rules and the judge caught both edited runs with nothing saved. Neither caught the two edited
  runs with a wrong date. The rules raised one false alarm, on C03.
- The hybrid did no better than the rules alone.

What went wrong during the runs: the manual prompt's S3 run froze while the laptop was in standby and
was run again (it still failed; the frozen record is in `results/before_fix/standby_25_december/`). Four
judge requests timed out and were repeated.

## Tasks 3 and 4 on Kaggle (25 December, `qwen3.5:9b`, judge `gemma4`)

Raw results: `results/benchmark/qwen3.5_9b/` and `results/workflow/`. One run per cell. Not comparable with
the Gemini results. Tables by question: `docs/REPORT_EVIDENCE.md`, Q5 to Q8.

**Task 3, 16 of 16 runs.** Searching once and verifying found 12 of 12 required findings with the fewest
tokens. The longer strategies found 6 to 8 of 12 for 4 to 6 times the tokens, though plan and execute and
ReAct had better supported claims (0.67 against 0.43). No strategy cited more than 0.21 of the required
passages. Metadata-enriched search text did worse than plain (14 against 20 of 24 findings).

**Task 4, 5 of 6 runs complete.** Proactive and adaptive found both noisy-week changes in time, and 2 and 3 of
the 3 story changes. Reactive found all of them, but only when someone next asked. Proactive made 14
unnecessary actions on the story. Adaptive saved few or no model calls. No leak and no duplicate effect.

The adaptive story run stopped at S10: it refused correctly but reported "failed", not "abstained", so S11 did
not run. Its numbers cover ten requests, not eleven. Two story runs also lost S05 to a model timeout.

## Word search against meaning search (27 December)

`python -m evals.search_compare`, with and without `--no-names`. No model requests.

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

## Variation (metamorphic) tests on Gemini (27 December)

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

## Task 1 brief repeated, and an investigation from start to finish (27 December)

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

## Task 4 noisy week on Gemini (27 December)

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

## NVIDIA model (27 December): two faults it exposed

Model `nvidia/nemotron-3.5-super-vl-120b-a12b`. Runs in `results/investigation_check_nvidia/`.

- **An empty answer passed for a finished one.** A reply cut off at the length limit was read as "no claims", and the
  report said every claim had passed. Fixed: a larger limit, a cut-off reply is an error, and no claims is said plainly.
- **Right quotations were refused.** PDFs store "fi" and "fl" as one joined character; the model writes two letters.
  Fixed in `lcf/proof.py`. Checked on the saved Task 3 runs: 3 of 95 claims had been refused for this reason, 23 others
  stay refused, and no accepted claim changes. The Task 3 scores were not recalculated, so its "claims supported" are
  slightly too low.
- After the first fix, R01 finished in 283 s with 13 calls and 6 supported claims. The recheck of the corrected
  response paused on a network timeout after 20 calls, partly because of the second fault.

## NVIDIA performance and the improved version (27 December)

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

## Four ways of working on NVIDIA, with the adaptive plan (27 December)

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

## Task 2 on NVIDIA (28 December)

Model `nvidia/nemotron-3.5-super-vl-120b-a12b`, six story requests, one run each. Source: `results/task2/summary.csv`.
S01 is the first request, when nothing has been remembered yet, so differences there are chance.

| Memory | Answer points | Without S01 | Earlier facts recalled | Memory text (characters) | Input tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| Full history | 25 of 25 | 19 of 19 | 12 of 12 | 36,567 | 452,107 | 863 |
| Case file (ours) | 24 of 25 | 19 of 19 | 11 of 12 | 7,322 | 323,249 | 788 |
| Running summary | 20 of 25 | 18 of 19 | 7 of 12 | 5,351 | 236,311 | 881 |
| Search | 17 of 25 | 13 of 19 | 5 of 12 | 5,790 | 327,603 | 729 |
| Recent messages | 16 of 25 | 16 of 19 | 5 of 12 | 3,966 | 361,138 | 712 |

- The case file did not win. It came within one point of full history with about a fifth of the memory text.
- Full history carried outdated details 9 times; none reached a final answer. No strategy leaked anything private.
- Forgetting: "30 March" was removed from 3 facts and 3 lines, and the other 25 facts were kept.
- **Lesson transfer did not show a benefit.** With two lessons the matter B request succeeded, with 9 saves refused for
  a wrong document ID; without them it was marked failed, with 7 refused. The lesson was about that very mistake. Both
  answers had the right content. The failed one was marked by code because it reported an action as "done".

## Task 4 on NVIDIA (28 December)

Same model, two trials with the same settings. Figures: `docs/REPORT_EVIDENCE.md`, Q7.

- Noisy week, both trials: proactive and adaptive found 2 of 2 changes in time, reactive 0 of 2.
- Story: adaptive finished both times (2 of 3 in time, 4 of 5 suggestions unnecessary). Proactive stopped at request 2
  of 11 both times and reactive once, after using all 10 model calls allowed for one request.
- The adaptive story run of the second trial was repeated because the laptop slept during it. The spoiled attempt is in
  `results/task4_laptop_slept/`.
- H1 held on the noisy week in both trials. On the story, adaptive found more in time than reactive, and proactive never
  finished. H2 was disproved on the noisy week: adaptive used as many calls as proactive in one trial and more in the
  other. H3 not supported: neither made an unnecessary suggestion. H5 held in every finished run. H11 held for proactive
  and adaptive. H12 was disproved: one adaptive story run held two reminder proposals for one hearing, one made unasked and one on request. H4 was not run.

## Task 3 on NVIDIA (28 December)

Same model, judge `qwen/qwen4-35b-a3b`, 16 of 16 runs. Figures: `docs/REPORT_EVIDENCE.md`, Q5 and Q6.

- Required findings: challenger 9 of 12, plan and execute 8, ReAct 7, retrieve and verify 7. Too close to rank.
- The longer strategies used 3 to 4 times the tokens. Their claims were better supported (83 to 96% against 75%).
- On `qwen3.5:9b` searching once found the most (12 of 12). On NVIDIA it did not. The order of the strategies depends on the model.
- H10 was disproved again: ReAct cited 0.21 of the required passages.
- With the normal limits (2 minutes a reply, 10 minutes a run) the runs kept pausing: 25 of 35 calls timed out in one of them.
  All 16 were run with 5 and 30 minutes. The app still has the normal limits, so a long investigation there can pause.
- One run crashed on a reply in an unexpected form (`'str' object has no attribute 'get'`) and passed when run again. **The cause is
  not fixed.** Another was cut off when the laptop slept and was carried on.

## Investigation (R01) on NVIDIA: pauses and what caused them

- Finished once in 283 seconds. The next attempt (13:24) paused at 10 minutes, and the laptop was asleep for part of it.
  The one after (13:35) paused with no sleep: each investigation has its own 10-minute limit.
- That last one was then carried on and finished: 29 model calls in all, 2 of them failed, 5 of 6 claims supported
  (`results/investigation_check_nvidia/resumed/log.txt`).
- **The recheck after the corrected response has not finished on NVIDIA.** Do not claim it has.
