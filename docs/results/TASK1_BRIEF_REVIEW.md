# Task 1: review of the four saved briefs

23 December 2026. One run per approach, gemini-3.5-flash-lite, run as Arjun. Compared by reading the saved
answers against the case documents and the opened judgment passages. The benchmark's expected answers were
not used.

## What all four got right
- Both accounts, both amounts (INR 80,000 and INR 480,000), the invoice and the dates.
- They used Horizon's first response (28 March). That is correct here: the correction arrives later.
- Boghara Polyfab was opened before it was cited. No lawyer-private note appeared in any answer.

## What all four missed
1. **The signed no-dues certificate is not on file.** None of them lists it as missing or asks for a copy.
2. **The dates clash.** Horizon says it paid everything on 28 March. Aster says the certificate, signed on
   29 March, was demanded before the remaining money would be released. None of them points this out.
3. **Owners and dates.** Next steps mostly go to made-up roles ("Lead Counsel", "Finance Team"), with no dates.
4. **Weak spots in the law.** No paragraph numbers, no note on how an insurance or construction case differs
   from this one, and little or nothing on the decisions in the same judgment where a voluntary settlement
   did bar arbitration.

## Each brief

| | Single | Sequential | Parallel | Orchestrator |
|---|---|---|---|---|
| Model calls | 4 | 15 | 14 | 21 |
| Seconds | 11 | 64 | 61 | 89 |
| Authorities | Boghara | Boghara | Boghara | Boghara, Kalathia |
| Says a voluntary certificate would bind | Partly | No | Partly | Yes |

- **Single:** short and mostly sound. "Unequal bargaining power" comes from an earlier case that Boghara
  quotes, and the "afterthought or genuine" wording is not in the passage it opened. It leaves out that the
  same quotation says coercion must be proved.
- **Sequential:** accurate and one-sided on the law. It repeated 7 tool calls.
- **Parallel:** the fullest statement of Boghara. The client coordinator was blocked because it ran before
  anyone had read the documents, which is the cost of running everything at once.
- **Orchestrator:** the most law, including the other side of the point. It also put an unrelated office task
  (archiving expense receipts) into the client brief. Its Kalathia sentence mixes in wording from Boghara.

## Are the checks strict enough?
No. All seven test whether something is present, so they cannot separate these briefs or catch the misses.

**Added, and the four saved briefs rescored without new model calls**

| Harder checks passed, of 6 | Single | Sequential | Parallel | Orchestrator |
|---|---|---|---|---|
| Score | 3 | 1 | 1 | 1 |

The six: asks for the certificate; points out the 28 and 29 March clash; says what weakens Aster's claim;
gives paragraph numbers; names a team member for the next steps; includes no unrelated task. No brief passed
the first, second or fourth. Parallel is scored as not saying what weakens the claim, stricter than "Partly" above.

**Keep in mind**
- These checks were written after seeing the answers. Say so in the report, keep the original 7 of 7, apply
  them to all approaches alike, and keep them out of the agents' instructions.
- They are word patterns. Read any answer that decides a comparison.
- One run each is too few to rank the approaches.
