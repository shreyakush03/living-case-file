# Task 2: memory lifecycle and results

## Memory lifecycle

```mermaid
flowchart TB
  S[Sources<br>case documents, judgments opened,<br>what a person says, what happened in a run]
  S --> G{Checks in code}
  G -->|readable, current, year shown,<br>not forgotten| M[(Kept on disk in SQLite<br>facts, earlier answers,<br>summaries, lessons)]
  V[Corrected document] -->|recheck facts,<br>hide old detail| M
  F[Person says forget] -->|remove and block| M
  M --> A{Same matter<br>and visibility?}
  A -->|yes| C[Selection and retrieval<br>by strategy, within a size limit]
  A -->|no| X[Not shown]
  C --> W[Agent does the request]
  W -->|recorded for next time,<br>even after a restart| S
```

| Stage | How it works |
|---|---|
| Sources | A saved fact names the document and version that show it, or says a person said it |
| Selection and retrieval | Each strategy takes a different slice. Similar passages are found by a search model on the laptop |
| Revision | A newer version marks facts that used the old one. Corrected dates and amounts are hidden in old answers |
| Deletion | Forgotten values leave facts, earlier answers and summaries. Work products are listed for a person to check. Source documents and the audit trail are kept |
| Access | Checked before recall. A fact is at least as restricted as its source. Each matter has its own fact names |
| Continuation after restart | Everything is on disk. Every test request ran in a new process |

Lessons are general rules about using the tools. The agent that writes one is given the error message, not case text.

<div class="page"></div>

## Main result: five strategies on NVIDIA

`nvidia/nemotron-3.5-super-vl-120b-a12b`, 28 December. Six story requests, one run each.

| Strategy | Answer points | Without the first request | Facts recalled | Facts lost | Context characters | Calls (+ memory) | Input tokens | Seconds | Leaks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full history | 25/25 | 19/19 | 12/12 | 0/12 | 36,567 | 38 + 0 | 452,107 | 863 | 0 |
| Case file (ours) | 24/25 | 19/19 | 11/12 | 1/12 | 7,322 | 36 + 1 | 323,249 | 788 | 0 |
| Running summary | 20/25 | 18/19 | 7/12 | 3/10 | 5,351 | 29 + 6 | 236,311 | 881 | 0 |
| Search past work | 17/25 | 13/19 | 5/12 | 3/8 | 5,790 | 36 + 0 | 327,603 | 729 | 0 |
| Recent only | 16/25 | 16/19 | 5/12 | 3/8 | 3,966 | 39 + 0 | 361,138 | 712 | 0 |

- **At the first request (S01) no strategy has any memory yet**, so differences there are chance: the scores ran from 0 to 6 of 6.
  "Without the first request" leaves it out. Compare strategies on that column or on facts recalled.
- **Our case file did not come first.** Full history was one ahead on answer points and on facts recalled, and level without the first request. The case file gave the model
  about a fifth of the memory text and used 28% fewer input tokens.
- Full history put outdated details in front of the model 9 times, the other four never. No answer used one.
- Case file writes: 28 of 29 justified, 1 of 2 outdated facts repaired (the check compares values only), 83 of 83 other facts kept.
- Search's refusal to Farah was correct in words, but the run was recorded as failed.
- Forgetting "30 March": 3 facts and 3 lines removed, no strategy still showed it, 25 of 25 other facts kept.
- One request in 185 ended in an error and was retried. Task 3 runs shared the request limit, so seconds include waiting.

## Earlier model: five strategies (gemini-3.5-flash-lite)

Six story requests, one run each.

| Strategy | Answer points | Facts recalled | Facts lost | Context characters | Calls (+ memory) | Input tokens | Leaks |
|---|---|---|---|---|---|---|---|
| Running summary | 24/25 | 8/12 | 3/11 | 5263 | 36 + 6 | 179256 | 0 |
| Case file (ours) | 24/25 | 10/12 | 2/12 | 8515 | 34 + 1 | 179745 | 0 |
| Recent history | 21/25 | 4/12 | 6/10 | 3999 | 29 + 0 | 125833 | 0 |
| Full history | 19/25 | 10/12 | 0/10 | 11980 | 30 + 0 | 164374 | 0 |
| Search past work | 18/25 | 8/12 | 2/10 | 5645 | 27 + 0 | 112622 | 0 |

## Earlier models: one strategy (case file), two Gemini models

| Measure | gemini-3.5-flash-lite | gemini-3.1-flash-lite |
|---|---|---|
| Answer points | 24/25 | 21/25 |
| Facts recalled | 10/12 | 10/12 |
| Qualifications kept | 6/9 | 9/10 |
| Justified writes (by the word check) | 11/14 | 10/10 |
| Model calls | 34 + 1 | 32 + 0 |
| Input tokens | 179745 | 116498 |
| Seconds | 136 | 249 |
| Leaks | 0 | 0 |

## How to read the earlier results

- One run per cell. Small differences mean little.
- The case file was changed after its first run, on the same requests. Its first run scored 23/25 and recalled 7/12.
- Two word checks that missed correct refusals were widened after the runs, and all answers were rescored.
- The 3.5 case file run came before three later fixes (fact names per matter, the year check, forgetting dates in
  any format). The 3.1 run came after them.
- Seconds include rate-limit waits and slow replies from the service.
- The repair count compares values only, so it misses facts saved again with the same value from a newer source.
- Lesson transfer: the one lesson learned did not help (5 calls and 1 error with it, 4 calls and none without).
- Forget: after a fix, 1 fact and 4 lines were removed and 11 of 11 other facts were kept.
