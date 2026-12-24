# Experiments

Earlier results for Tasks 1 to 3 are in `docs/FINDINGS.md`. Below: Task 4. **No real-model run yet.**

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
None with a real model yet.

**Machinery check, 24 December, stand-in model (not a result).** All six runs finished, saved
each approved action once across the crash, and leaked nothing. The stand-in always reads
correctly, so its recall says nothing about a real model. It did show one thing about the
design: on the noisy case adaptive made 2 reviews to proactive's 4, but both used 15 model
requests, because a skipped document is still read when someone next asks. **H2 is likely to
be disproved** when requests follow the updates, as they do in both cases. On the supplied
story adaptive reviewed all three windows, the same as proactive.

H4 is not runnable yet: there is no switch to turn the links off.
