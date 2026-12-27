# Living Case File: build concept for the VAIDH assignment

Dec 22, 2026 · @Shreya

## The idea: a case file that knows when it is wrong

Most legal assistants answer a question and forget why. This one links every fact, research claim, task and approval to the exact source version behind it. When a source changes, the app finds what depended on it, repairs only that, and shows the team what it did.

Four features make it memorable in a demo:

- **Ripple view.** A corrected reply or amended court notice arrives, and the affected brief lines, memories and approvals turn amber. Unrelated records stay untouched.
- **Opposing counsel agent.** A second agent tries to defeat each research finding before Kavya sees it, using passages from the court library.
- **Kill switch.** You stop the worker just after a reminder is saved. It restarts, checks what was really saved, and does not create a duplicate.
- **Same question, different person.** Nisha, Meera and Farah ask for the same file and each gets only what they may see.

Permissions, approvals and duplicate checks run in ordinary code. The language model plans, reads and argues, but it cannot grant itself access.

## What the data gives us

The supplied validator passes on your copy. The pack holds 230 court records, eight saved outputs for each one, two search indexes of 3,262 passages, and a 16-event client story.

| Data | What is in it | How the app uses it |
| --- | --- | --- |
| `story/` | Six people, ten document versions, 11 requests, 16 events | Drives the live demo, one event at a time |
| `documents/` | Full court text with sentence positions | Final check for every quotation |
| `rag/plain`, `rag/metadata` | Two ways to search the same passages | Finds candidate judgments; both are compared |
| Citations, rhetorical roles | Cases cited; whether a passage is argument, analysis or ruling | Follows authorities; separates what a party argued from what the court held |
| Summaries, conclusions | Short versions and outcomes | Cheap first look before opening full text |
| Metadata, document type, entities | Names, dates, courts, labels | Filters and lookups |
| `research/questions.jsonl` | Three investigation questions | Compares investigation strategies |
| `common/cases.json` | 12 separate test cases | Baseline against final system |

### Traps and clues already in the files

- **The date correction matters.** Horizon first said it paid on 28 March, then changed that to 30 March. The certificate is dated 29 March. So on Horizon’s own corrected account, the certificate came before the payment. That fits Aster’s story but does not prove it.
- **The offered citation is irrelevant.** The Gamdoor Singh passage comes from a government employee’s voluntary retirement case.
- **The useful authorities form a chain.** Kalathia cites NTPC v Reshmi Constructions and Boghara Polyfab, which are both in the library. It also cites Ambica Construction, which I could not find there by title. The app must say so instead of inventing its contents.
- **Boghara cuts both ways.** It describes a discharge signed under financial pressure as not voluntary. It also describes a settlement accepted under financial pressure as a free choice. A summary could easily drop one half.
- **Two clients share an invoice number.** Matters A and B both use INV-2026-017 for INR 480,000, so a careless search will leak private data.
- **The helper outputs have gaps.** 129 of 230 metadata records have no court and 49 have no citations. They are leads, not truth.
- **More metadata is not always better.** For the sample no-dues question, plain search ranks Kalathia first. Metadata search ranks it fourth among the cases found.

These are notes for you. They must not be written into the agent’s prompts, or the tests would mean nothing. I have not opened either scoring file, `expected.json` or `reference_evidence.json`.

## The five tasks

Each task adds one layer to the same app, and each comparison is a setting that can be switched.

| Task | What it really tests | What we build | What we compare |
| --- | --- | --- | --- |
| 1. Orchestration | Can it choose the right steps and tools, and replan? | A planner that writes a task graph, runs independent steps in parallel and stops when it has enough | Single agent; fixed sequence; parallel specialists; adaptive planner |
| 2. Memory | Can it remember, correct and forget safely? | The versioned case file, plus lessons saved from past runs | Recent history only; full history; plain search memory; versioned case file. Also two model settings |
| 3. Investigation | Can it challenge its own findings? | Search, follow citations, attack the finding, then reopen or stop | Search once; iterative search; citation chain; iterative search with opposing counsel. Each one verifies its claims |
| 4. Proactive work | Does it act at the right time, and survive a crash? | A change watcher, exact approvals, and a ledger of saved actions | Reactive; proactive; adaptive. All three face the same crash |
| 5. Evaluation | Can it prove it improved? | A failure labeller and a small prompt optimiser with rollback | Static, manual and automatic prompts. Evaluators: final outcome only; rules on saved state; model judge; rules plus judge |

The brief also requires:

- 36 common-case runs: 12 for the baseline, 12 for the final system, and 12 repeats of C10 and C12
- One ablation, where we remove a component and measure the effect. I suggest removing opposing counsel.
- One reduced-budget comparison
- Two custom stress cases, frozen before any prompt tuning
- Deeper investigation of two report questions. I suggest Q3 (what compression loses) and Q8 (approval changes and crashes).

### Suggested tools

Python, SQLite for saved state, NumPy for search, Streamlit for the screen, and our own small agent loop. A small loop is easier for you to explain and change in an interview than a large framework.

## Free API or local model

Use a free API as the main model and keep a local model as backup. A free API runs on a company’s computers and you call it over the internet with a key. A local model is downloaded and runs on your own laptop.

|  | Free API | Local model |
| --- | --- | --- |
| Quality | Usually stronger at planning and tool use | Limited by what your laptop can hold |
| Speed | Usually fast | Can be slow without a good GPU |
| Limits | Daily and per-minute caps | No caps, only your laptop’s time |
| Internet | Needed | Needed only for the download |
| Privacy | Text goes to the provider | Text stays on your laptop |
| Setup | Create a key | Install Ollama and download a model |

- **Gemini** lists several models with free input and output, including `gemini-3.8-flash` ([pricing](https://aistudio.google.com/docs/pricing)). Google may use free-tier text to improve its products. That is acceptable here because the client records are fictional and the judgments are public. Your exact limits appear only in [AI Studio](https://aistudio.google.com/rate-limit).
- **Groq** lists 100 requests and 200,000 tokens a day for each of its main chat models ([rate limits](https://console.groq.com/docs/rate-limits)). That is too small to be our only model.

My rough estimate is 700 model calls for the final experiments and 1,500 to 2,000 including development. Every method inside one comparison must use the same model, so we should not switch halfway through.

Searching with new questions also needs a free local model, BGE-M3, which runs on an ordinary processor.

## Schedule to 28 December, 11:00 AM IST

1. **23 December:** data tools, permissions, saved state, action sandbox, benchmark adapter and the single-agent baseline.
2. **24 December:** Tasks 1 and 2, with the first ripple view on screen.
3. **25 December:** Tasks 3 and 4, including the crash and restart.
4. **26 December:** Task 5, then freeze the prompts and start the experiments.
5. **27 December:** finish the runs by midday. Handwrite the report and record the video.
6. **28 December, morning:** check the links and submit.

### Main risks

- **Model limits run out.** We cache compatible results, keep each comparison to two cases, and test the key’s limits first.
- **Scope grows too large.** Visual polish is not assessed, so the ripple view stays simple.
- **You cannot explain the code.** We end each day with a short walkthrough. The report must be in your handwriting and the video in your own voice.
