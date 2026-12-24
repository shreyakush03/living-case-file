# Task 5: how it works

24 December 2026. **Built. Not yet run with a real model.** Most of it was coded on 23 December;
an earlier version of this file proposed building it again, which was a mistake.

| Part | Where |
| --- | --- |
| Failure causes (planning, memory, context, prompts, tools, reasoning; rules in code) | `lcf/evaluate.py`, `attribute` |
| Optimiser with rollback, at most 2 rounds | `optimise`, `decide` |
| Prompts: static, manual, automatic | `lcf/agent.py`, `prompts/manual.txt`, `prompts/automatic.txt` |
| Evaluators: final outcome, rules on state, model judge, rules plus judge | `lcf/evaluate.py` |
| Frozen traces (20 at most, some edited to look successful and marked so) | `evals/experiments.py`, `freeze` |
| Proposed system: one agent, kept instructions, no success claim without a saved action | `proposed.py`, `confirm` |
| Two stress cases, frozen | `stress/` |
| Ablation: saved memory removed (C03, C04, C05) | `ablation` |
| Smaller budget: 6 model calls (C01, C05, C10, C12) | `budget` |

**Acceptance rule, fixed before any run:** keep a change only if no case has a violation, no passing
case starts failing, and more cases pass.

**Limits.** Development cases are four of the public common cases, so only the stress cases test
unfamiliar work. We wrote the stress cases ourselves. The edited traces are the kind of fault the
rules were written for, which favours the rules evaluator. Failure causes are read from fixed rules,
not by a model.
