# Final runs, 25 to 27 December

PowerShell, on the laptop. The Gemini quota resets at 1:30 PM IST. If a day stops on the quota, run
the same command again the next day; finished runs are kept.

## Every time you open a new window

```powershell
cd C:\Users\ASUS\Downloads\VAIDH_Agentic_AI_Assignment\living-case-file
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$env:LCF_PROVIDER = "gemini"
$env:LCF_MODEL = "gemini-3.5-flash-lite"
$env:LCF_JUDGE_MODEL = "gemini-3.1-flash-lite"
```

## Once, before any new run: move the old results aside

Nothing is deleted. Without this, saved runs from before the fixes would be reused.

```powershell
New-Item -ItemType Directory -Force results\before_fix | Out-Null
foreach ($n in "benchmark","benchmark_first_try","task5","task5_before_fix","metamorphic","workflow_first_run") {
    if (Test-Path "results\$n") { Move-Item "results\$n" results\before_fix\ }
}
```

## Any time before 1:30 PM on 25 December (no model requests)

```powershell
& $py -m unittest discover tests
& $py -m evals.patterns_eval --rescore
```

## 25 December, after 1:30 PM

```powershell
cd VAIDH_Agentic_AI_Data_230\common
& $py check.py --only C04 C06 C07 C09 C11 --output ..\..\results\proposed_first_look.json --agent $py ..\..\proposed.py
cd ..\..
& $py -m evals.experiments all
```

Afterwards, check `results\task5\gemini-3.5-flash-lite\labels.csv` and correct any wrong label, then
run `& $py -m evals.experiments evaluators` (saved judgements are reused).

## 26 December, after 1:30 PM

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
