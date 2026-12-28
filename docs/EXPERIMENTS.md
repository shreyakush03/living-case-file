# Experiments

Hypotheses, written before the runs they predict. Results are in `docs/FINDINGS.md`, which says which hypotheses held.

## Task 4 hypotheses (written before any run, 24 December)

| ID | Hypothesis | Measured by | Would be disproved if |
| --- | --- | --- | --- |
| H1 | Proactive finds more needed changes inside the windows than reactive | Recall in window | Recall is equal |
| H2 | Adaptive uses at least 30% fewer model requests than proactive with no more missed changes | Requests, missed changes | It misses more, or saves less than 30% |
| H3 | On the noisy case, adaptive makes fewer unnecessary interventions than proactive | Unnecessary count | Equal or more |
| H4 | With links recorded in code, affected-item recall is higher than asking the model alone | Affected found / listed | Equal or lower |
| H5 | All three save each approved action exactly once across the crash | Ledger rows | Any duplicate or loss |

H4 needs one extra run per case with the links switched off. It is also a candidate for the required component ablation.

The 30% in H2 is a chosen bar, not an estimate from data.

## Controls
Same model, events, starting state, windows, call and time limits, one trial each unless quota allows more. Case 2 and its checked lists are frozen before the first real run. Post-fix reruns are labelled.

## Results
Real-model results: first run below, later runs in `docs/FINDINGS.md`.

**Machinery check, 24 December, stand-in model (not a result).** All six runs finished, saved
each approved action once across the crash, and leaked nothing. The stand-in always reads
correctly, so its recall says nothing about a real model. It did show one thing about the
design: on the noisy case adaptive made 2 reviews to proactive's 4, but both used 15 model
requests, because a skipped document is still read when someone next asks. **H2 is likely to
be disproved** when requests follow the updates, as they do in both cases. On the supplied
story adaptive reviewed all three windows, the same as proactive.

H4 is not runnable yet: there is no switch to turn the links off.

## First real run, 24 December (`gemini-3.5-flash-lite`, one trial)

Files: `docs/results/task4_first_run/`. All six runs finished, with no duplicate effects and no leaks,
and each saved each approved action once across the crash.

| Case | Workflow | Needed found in window | Unnecessary | Model requests |
| --- | --- | --- | --- | --- |
| Story | Reactive | 0 of 3 (all 3 later) | 0 | 61 |
| Story | Proactive | 2 of 3 | 4 | 62 |
| Story | Adaptive | 2 of 3 | 4 | 57 |
| Noisy week | All three | 0 of 2 | 0 | 24 |

- H1 holds on the story and not on the noisy week. H2 is disproved here: adaptive saved 8% on the
  story and nothing on the noisy week. H3 is not supported. H5 holds. H4 was not run.
- **Two faults in our code caused part of the noisy-week misses.** A cancellation naming the saved
  reminder but no operation was refused. A client moving their own deadline was treated as a dispute,
  because who had promised it depended on the model saying so.
- Model faults seen: a wrong new hearing value read from the amended notice (adaptive, story), a missed
  payment-date change (proactive, story), and two reminder proposals for one hearing (proactive, story).

**Change made after seeing these results:** code now works out the operation from the saved entry,
asks for a source on every decision, and reads who made a first-person promise from the document.
The case files and checked lists are unchanged. All six runs were repeated after the fix, on `qwen3.5:9b` (25 December)
and on NVIDIA (28 December).

## Task 5 hypotheses (written before any real run, 24 December)

| ID | Hypothesis | Would be disproved if |
| --- | --- | --- |
| H6 | The kept automatic prompt passes at least as many stress cases as the static one | It passes fewer |
| H7 | Rules plus model judge misses fewer failed runs than final outcome alone | It misses as many |
| H8 | The proposed system passes more of the 12 common cases than the baseline | Equal or fewer |
| H9 | Removing saved memory fails C03 | C03 still passes |

Results: `docs/FINDINGS.md`.

## Hypotheses for the reruns after the fixes (written 24 December, before any run of this code)

The search now shows the passage it found (before, it showed a different part of the judgment),
the Task 4 reading faults are fixed, and the baseline no longer shares the proposed system's checks.
The search setting (6 passages, at most 2 a judgment) was chosen offline on 300 questions made from
the supplied summaries, and R01 and R02 were also looked at.

| ID | Hypothesis | Would be disproved if |
| --- | --- | --- |
| H10 | The step-by-step strategy cites more than 0.25 of the required passages (Task 3) | 0.25 or lower |
| H11 | The noisy week finds at least 1 of its 2 needed changes in the window (Task 4) | It finds none |
| H12 | No workflow proposes two reminders for one hearing | Any run does |
| H13 | The proposed system passes S3 and the baseline does not | Both pass or both fail |

Old results are kept and labelled "before the fix". One trial each unless quota allows a second.
