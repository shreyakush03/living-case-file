# Experiments

Earlier results for Tasks 1 to 3 are in `docs/FINDINGS.md`. Below: Task 4. **Nothing has been run.**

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
None yet.
