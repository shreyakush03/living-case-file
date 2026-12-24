# Decisions and trade-offs

Shreya approved the direction on 24 December. Older decisions are in the plan files.

| # | Date | Decision | Alternative | Why | Cost of the choice | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 24 Dec | Extend the existing store, tools and story replay | A new Task 4 app | One application is required; replay and crash already work | Changes to shared tools can move common-case results | Built |
| 2 | 24 Dec | Work out what is affected from each item's saved sources when needed; no links table | Graph database | Tens of items; no new service | Only items that record their sources can be found | Built |
| 3 | 24 Dec | Approval and duplicate checks compare facts and effects, in code | Compare IDs only (today) | Two confirmed gaps | Risk of blocking a valid repeat; needs a test | Built |
| 4 | 24 Dec | Task 4 review flow in plain Python with step records in SQLite; Task 3 stays on LangGraph | LangGraph; Pydantic AI with DBOS; Temporal | The flow is short, and the ledger is what guarantees one effect. LangGraph reruns a resumed node and DBOS steps are at-least-once, so neither replaces it. Not tried here | We write resume logic ourselves; one framework fewer to show for Task 4 | Built |
| 5 | 24 Dec | n8n is not in the scored runs | n8n drives all three strategies | No service is required; runs must replay identically; n8n would add a second decision-maker | Less n8n to show for Task 4; Task 3 already shows it | Built |
| 6 | 24 Dec | Adaptive's gate is rules in code only | Model decides every time; learned trigger | No call to decide; explainable; no training data | Rules can miss a new kind of change | Built |
| 7 | 24 Dec | One reviewing agent, not one per role | Specialist team | Task 1 found no gain from more agents on the brief | Less to show as "multi-agent" | Built |
