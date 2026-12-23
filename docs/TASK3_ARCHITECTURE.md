# Task 3: how it is built

Written phase by phase. Plan: [TASK3_PLAN.md](TASK3_PLAN.md).

## Phase 2: the shared foundations

Every strategy stands on these four pieces, which is what makes the later comparison fair.

| File | Purpose | The idea to explain |
| --- | --- | --- |
| `lcf/investigation/state.py` | What one investigation knows | Plain data, so it can be saved. Each run works on a copy of the database |
| `lcf/investigation/evidence.py` | One format for passages, search, following citations | A passage keeps its source, version, place and hash |
| `lcf/investigation/verifier.py` | The claim check | Code checks first, then one model judgement |
| `lcf/investigation/checkpoints.py` | Saved progress | LangGraph stores the state after each step under the investigation ID |

### The claim check, in order

1. Does the source exist, and may this person read it? (code)
2. Is it the right version, with unchanged text? (code)
3. Is the quotation really there? (code)
4. Did the investigator open that passage? (code)
5. Search for other passages, then ask the model once, in a fresh context: does it support
   the claim, does context change it, does the claim go too far, does another passage conflict?

A failed code check never reaches the model. A contrary quotation counts only if code finds
those words in a passage the model was shown.

| Result | When |
| --- | --- |
| supported | All checks pass and nothing conflicts |
| contradicted | The passage, or another one, cannot be true together with the claim |
| unsupported | A code check fails, the passage does not support it, or the claim goes too far |
| unresolved | Only partly supported, context limits it, the version was replaced, or the model could not be asked |

### Following citations

Patterns read law report citations (SCC, AIR, SCR) from a passage, plus those the saved
citation annotation places there. A citation matching a judgment in the library can be
opened. The others are listed as unavailable, so nothing is assumed about them.

### Limits of this phase

- The support judgement is one model's opinion. It is checked by hand later.
- Citations written in other styles, or cases named without a citation, are not followed.
- Search is by keyword.

### Try it

    python -m unittest tests.test_investigation
    python -m evals.check_citation --offered R01
