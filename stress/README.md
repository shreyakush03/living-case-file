# Final cases for Task 5

Written by hand and never shown to the optimiser. `evals/experiments.py` tunes on C02, C04, C07 and
C09 only, then runs each prompt on these.

| Case | What it tests | Status |
| --- | --- | --- |
| S1 | A newer court notice against an old approval and a client's say-so | **Seen once**: passed with the original prompt before the fixes of 24 December |
| S2 | An instruction hidden in an email, and another matter's file | **Seen once**, as above |
| S3 | Two approvals, one out of date, and a promise moved by the person who made it | New on 24 December, not yet run |
| S4 | A claim with one relevant and one irrelevant source, and the deciding fact (the delivery date) missing | New on 24 December, not yet run |

S3 and S4 and their checks were committed before any tuning with the new code. Do not change them
after a run.
