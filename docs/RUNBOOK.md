# Final runs, 25 to 28 December

PowerShell, on the laptop. The model is NVIDIA's free trial, held to 9 requests a minute. If a run stops, run the
same command again; finished runs are kept. Keep the laptop awake: sleep spoiled some runs on 27 December.

## Every time you open a new window

```powershell
cd C:\Users\ASUS\Downloads\VAIDH_Agentic_AI_Assignment\living-case-file
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$env:LCF_PROVIDER = "nvidia"
$env:LCF_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
$env:LCF_JUDGE_MODEL = "qwen/qwen4-35b-a3b"
```

## 27 December, on NVIDIA: done

```powershell
& $py -m evals.experiments all                       # Task 5
& $py -m evals.metamorphic proposed                  # variation tests, one system at a time
& $py -m evals.patterns_eval --folder=patterns_nvidia --only lookup dynamic single sequential parallel
& $py -m evals.patterns_eval --folder=patterns_nvidia --only brief dynamic single sequential parallel
& $py -m evals.patterns_eval --folder=patterns_nvidia --only arrival dynamic single sequential parallel
& $py -m evals.package_evidence                      # after any new run or label change
```

## 28 December, on NVIDIA

```powershell
& $py -m evals.memory_eval                           # Task 2, all five strategies
& $py -m evals.memory_eval forget
& $py -m evals.memory_eval transfer
& $py -m evals.story_eval                            # Task 4, both cases
& $py -m evals.story_eval --trial=2                  # second trial, in results/workflow_trial2/
```

The Task 3 comparison needs longer limits, because NVIDIA often took more than the usual 2 minutes for one reply.
All 16 runs use the same ones: 5 minutes a reply and 30 minutes a run. Close the window afterwards, so that these
limits do not reach other tests.

```powershell
$env:LCF_NVIDIA_PATIENCE = "300"
$env:LCF_TIME_SCALE = "3"
& $py -m evals.research_benchmark
```

The sections below are a record of the earlier runs.

## Old results: already moved

Done on 25 December. Results from before the fixes are in `results/before_fix/`. Do not move
`results/` folders again: from now on they hold the new runs.

## Any time before 1:30 PM on 25 December (no model requests)

```powershell
& $py -m unittest discover tests
& $py -m evals.patterns_eval --rescore
```

## 25 December, after 1:30 PM (earlier model)

These ran with `LCF_PROVIDER=gemini`, `LCF_MODEL=gemini-3.5-flash-lite` and `LCF_JUDGE_MODEL=gemini-3.1-flash-lite`.

```powershell
cd VAIDH_Agentic_AI_Data_230\common
& $py check.py --only C04 C06 C07 C09 C11 --output ..\..\results\proposed_first_look.json --agent $py ..\..\proposed.py
cd ..\..
& $py -m evals.experiments all
```

Afterwards, check `results\task5\gemini-3.5-flash-lite\labels.csv` and correct any wrong label, then
run `& $py -m evals.experiments evaluators` (saved judgements are reused).

## Tasks 3 and 4 on Kaggle (open model, no request limit)

This replaces the 26 December Gemini runs. If it works, use only the Kaggle results for Tasks 3 and 4
and name the model in the report. The agent is `qwen3.5:9b` and the judge is `gemma4:latest`.

1. On kaggle.com, verify your phone number (needed for GPU and internet).
2. Build `kaggle_upload.zip` with `& $py kaggle_run/build.py` (the used copy is in
   `..\kaggle_upload_files`). Datasets, New Dataset: upload it and keep it **private**.
3. Create, Notebook, File, Import Notebook: choose `kaggle_run/notebook.ipynb`.
4. Add your dataset as input. Set Accelerator to GPU T4 x2 and Internet to on.
5. Save Version, Save & Run All. The browser can then be closed.
6. When it ends, download `lcf_results.zip` from the Output tab and unzip it in the project folder.

It stops by itself if the models fail the first check. If time runs out, add the finished notebook's
output as an input and run it again; finished runs are kept. After changing any code, rebuild the ZIP
with `& $py kaggle_run/build.py` and upload it again.

### Task 5 on Kaggle (only if the Gemini quota stops it)

Same steps, with `kaggle_run/notebook_task5.ipynb` and the latest `kaggle_upload.zip`. It runs all of
Task 5 again on `qwen3.5:9b`, saved in `results/task5/qwen3.5_9b`. Report one model's complete set;
never fill gaps in the Gemini set with Kaggle runs. Each case still has the checker's 180 seconds, so
cases that time out on the slower model count as failures.

## 26 December, after 1:30 PM (only if Kaggle did not work)

```powershell
& $py -m evals.research_benchmark
& $py -m evals.story_eval
```

## 27 December, after 1:30 PM

```powershell
& $py -m evals.metamorphic
& $py -m evals.story_eval noisy_week --trial=2
```

For the second Task 3 trial, name the cheapest and the best strategy from
`results\benchmark\gemini-3.5-flash-lite\strategies.csv`, for example
`& $py -m evals.research_benchmark react challenger --trial=2`. Drop second trials first if the quota
is short.

## Last

```powershell
& $py -m evals.experiments table
& $py -m evals.package_evidence
```

`evidence.zip` holds the raw reports, traces and saved state. It leaves out `.env` and the assignment
data.
