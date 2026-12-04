<#
.SYNOPSIS
  The fine-tuning pipeline in one unattended run, for the laptop GPU.

.DESCRIPTION
  Started by hand by the project owner, typically before leaving the machine overnight.
  Nothing in the repository calls this script or train.py: no hook, no CI step, no other script.

  Default run, in this order:
    setup          create jobs\finetune\.venv and install the pinned libraries (first run only)
    build dataset  ONLY when data\all.jsonl is missing AND -BuildDataset is given (it calls a
                   hosted model and costs money, so it also needs -CostCapUsd)
    review export  reserve the rows for hand-checking, when data\review_selection.json is missing
    split          train / val / test by idea; every reserved idea goes to the test set
    train          the LoRA adapter
    export         merge the adapter and write the GGUF commands (run them if llama.cpp is found)

  Evaluation is not part of the default run. Run it with -Evaluate after the review sheet has
  been filled in and imported (python -m iv_finetune.review import).

  A step whose outputs already exist is skipped, so the script can be started again after a
  failure and continues where it stopped. -Force runs split, train, export and evaluate again.
  It never rebuilds a dataset that exists and never changes the review selection.

  Everything is written to jobs\finetune\logs\run_all-<timestamp>.log. The script stops at the
  first step that fails and exits with a non-zero code.

.PARAMETER BuildDataset
  Allow the dataset to be built when data\all.jsonl is missing. Needs -CostCapUsd, one of
  -Snapshot or -KbUrl, and OPENROUTER_API_KEY set in this shell.
.PARAMETER CostCapUsd
  Passed to build_dataset as --max-cost-usd: drafting stops before the total passes it.
.PARAMETER Snapshot
  Knowledge-base snapshot (.jsonl or .jsonl.gz of cards) for build_dataset.
.PARAMETER KbUrl
  Base URL of a running knowledge base for build_dataset, instead of -Snapshot.
.PARAMETER Evaluate
  Also run the comparison of base, fine-tuned and hosted model on the hand-checked rows.
.PARAMETER AllowUnchecked
  With -Evaluate: write a table marked PROVISIONAL when fewer than 60 rows are hand-checked.
.PARAMETER SkipHosted
  With -Evaluate: leave the hosted model out (no key needed, nothing is paid).
.PARAMETER LlamaCppDir
  llama.cpp folder with convert_hf_to_gguf.py and llama-quantize (or set LLAMA_CPP_DIR).
.PARAMETER Force
  Run split, train, export and evaluate even when their outputs exist.
.PARAMETER DryRun
  Print the plan and stop. Nothing is installed, written or run.
.PARAMETER SetupOnly
  Install the environment (jobs\finetune\.venv) and stop. No dataset, model or key is needed.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File jobs\finetune\run_all.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File jobs\finetune\run_all.ps1 -BuildDataset -CostCapUsd 0.50 -Snapshot data\kb\cards.jsonl.gz
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File jobs\finetune\run_all.ps1 -Evaluate
#>
[CmdletBinding()]
param(
    [switch]$BuildDataset,
    [double]$CostCapUsd = 0,
    [string]$Snapshot = "",
    [string]$KbUrl = "",
    [switch]$Evaluate,
    [switch]$AllowUnchecked,
    [switch]$SkipHosted,
    [string]$LlamaCppDir = "",
    [switch]$Force,
    [switch]$DryRun,
    [switch]$SetupOnly
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$TorchVersion = "2.14.1"
$TorchIndex = "https://download.pytorch.org/whl/cu130"

$JobDir = $PSScriptRoot
$DataDir = Join-Path $JobDir "data"
$OutputDir = Join-Path $JobDir "output"
$VenvDir = Join-Path $JobDir ".venv"
$Py = Join-Path $VenvDir "Scripts\python.exe"
$Requirements = Join-Path $JobDir "requirements-train.txt"
$InstallMark = Join-Path $VenvDir ".requirements-installed"
$LogDir = Join-Path $JobDir "logs"
$LogFile = Join-Path $LogDir ("run_all-{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))

$AllFile = Join-Path $DataDir "all.jsonl"
$SelectionFile = Join-Path $DataDir "review_selection.json"
$LatestFile = Join-Path $OutputDir "latest.json"
$ComparisonFile = Join-Path $OutputDir "comparison.json"

if (-not $LlamaCppDir -and $env:LLAMA_CPP_DIR) { $LlamaCppDir = $env:LLAMA_CPP_DIR }

# --------------------------------------------------------------------------- helpers

function Write-Log {
    param([string]$Text = "")
    Write-Host $Text
    if (-not $DryRun) { Add-Content -LiteralPath $LogFile -Value $Text -Encoding UTF8 }
}

function Stop-Run {
    param([string]$Message, [int]$Code = 1)
    Write-Log ""
    Write-Log "FAILED: $Message"
    if (-not $DryRun) { Write-Log "log: $LogFile" }
    exit $Code
}

function Invoke-Logged {
    # Runs a program, copies every output line to the console and the log, and returns its exit code.
    param([string]$Exe, [string[]]$Arguments)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"   # a line on stderr is output here, not an error
    try {
        & $Exe @Arguments 2>&1 | ForEach-Object {
            $line = "$_"
            Write-Host $line
            Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
        }
        return $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previous
    }
}

function Read-Json {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    try { return (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json) } catch { return $null }
}

function Test-AllExist {
    param([string[]]$Paths)
    foreach ($path in $Paths) { if (-not (Test-Path -LiteralPath $path)) { return $false } }
    return $true
}

function Get-RequirementsHash {
    return (Get-FileHash -LiteralPath $Requirements -Algorithm SHA256).Hash + " torch==$TorchVersion"
}

# --------------------------------------------------------------------------- what is already there

$haveVenv = (Test-Path -LiteralPath $Py) -and (Test-Path -LiteralPath $InstallMark) -and
    (([string](Get-Content -LiteralPath $InstallMark -Raw)).Trim() -eq (Get-RequirementsHash))
$haveDataset = Test-Path -LiteralPath $AllFile
$haveSelection = Test-Path -LiteralPath $SelectionFile
$haveSplit = Test-AllExist @(
    (Join-Path $DataDir "train.jsonl"), (Join-Path $DataDir "val.jsonl"),
    (Join-Path $DataDir "test.jsonl"), (Join-Path $DataDir "split.json"))

$latest = Read-Json $LatestFile
$haveAdapter = $false
$haveMerged = $false
$haveGguf = $false
if ($null -ne $latest) {
    if ($latest.PSObject.Properties.Name -contains "adapter_dir") {
        $haveAdapter = Test-Path -LiteralPath (Join-Path $latest.adapter_dir "adapter_config.json")
    }
    if ($latest.PSObject.Properties.Name -contains "merged_dir") {
        $haveMerged = (Test-Path -LiteralPath (Join-Path $latest.merged_dir "config.json")) -and
            (Test-Path -LiteralPath (Join-Path $latest.run_dir "gguf_commands.ps1"))
    }
    if ($latest.PSObject.Properties.Name -contains "gguf") { $haveGguf = Test-Path -LiteralPath $latest.gguf }
}
# Export is complete when the merged model and the commands exist, and the GGUF too if llama.cpp was named.
$haveExport = $haveMerged -and ($haveGguf -or -not $LlamaCppDir)
# A comparison marked provisional does not count once the labels are meant to be hand-checked.
$comparison = Read-Json $ComparisonFile
$haveComparison = $null -ne $comparison
if ($haveComparison -and -not $AllowUnchecked -and ($comparison.PSObject.Properties.Name -contains "provisional") -and $comparison.provisional) {
    $haveComparison = $false
}

# --------------------------------------------------------------------------- the plan

$steps = New-Object System.Collections.ArrayList

function Add-Step {
    param([string]$Name, [bool]$Run, [string]$Why, [string]$Duration, [string[]]$Arguments = @())
    [void]$steps.Add([pscustomobject]@{ Name = $Name; Run = $Run; Why = $Why; Duration = $Duration; Arguments = $Arguments })
}

Add-Step "setup" (-not $haveVenv) $(if ($haveVenv) { "the environment is installed" } else { "create .venv, install PyTorch $TorchVersion and requirements-train.txt" }) `
    "10 to 25 min (about 3 GB of downloads, first run only)"

if ($haveDataset) {
    Add-Step "build dataset" $false "data\all.jsonl exists (it is never rebuilt by this script)" "-"
}
elseif ($BuildDataset) {
    $buildArgs = @("-m", "iv_finetune.build_dataset", "--max-cost-usd", $CostCapUsd.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    if ($Snapshot) { $buildArgs += @("--snapshot", $Snapshot) }
    if ($KbUrl) { $buildArgs += @("--kb-url", $KbUrl) }
    Add-Step "build dataset" $true "data\all.jsonl is missing and -BuildDataset was given (cost cap `$$CostCapUsd)" `
        "40 to 90 min (up to about 1,440 hosted calls, one after another; stops at the cost cap)" $buildArgs
}
else {
    Add-Step "build dataset" $false "NOT POSSIBLE: data\all.jsonl is missing and -BuildDataset was not given" "-"
}

Add-Step "review export" (-not $haveSelection) $(if ($haveSelection) { "data\review_selection.json exists (the reserved rows stay as they are)" } else { "reserve the rows for hand-checking and write the review sheet" }) `
    "under 1 min" @("-m", "iv_finetune.review", "export")

$runSplit = $Force -or -not $haveSplit -or -not $haveSelection
Add-Step "split" $runSplit $(if ($runSplit) { "write train, val and test by idea" } else { "train.jsonl, val.jsonl, test.jsonl and split.json exist" }) `
    "under 1 min" @("-m", "iv_finetune.split")

$runTrain = $Force -or $runSplit -or -not $haveAdapter
Add-Step "train" $runTrain $(if ($runTrain) { "train the LoRA adapter" } else { "output\latest.json points at a finished adapter" }) `
    "10 to 40 min on an 8 GB GPU (plus about 3 GB of model download the first time)" @("-m", "iv_finetune.train")

$runExport = $Force -or $runTrain -or -not $haveExport
$exportArgs = @("-m", "iv_finetune.export")
if ($haveMerged -and -not $runTrain -and -not $Force) { $exportArgs += "--skip-merge" }
if ($LlamaCppDir) { $exportArgs += @("--llama-cpp-dir", $LlamaCppDir) }
Add-Step "export" $runExport $(if ($runExport) { "merge the adapter, write the GGUF commands" + $(if ($LlamaCppDir) { " and run them" } else { " (run only if llama.cpp is on PATH: no llama.cpp folder was named)" }) } else { "the merged model and the GGUF commands exist" }) `
    "5 to 10 min for the merge, 5 to 10 min more for GGUF conversion and quantisation" $exportArgs

if ($Evaluate) {
    $runEvaluate = $Force -or $runTrain -or -not $haveComparison
    $evaluateArgs = @("-m", "iv_finetune.evaluate")
    if ($AllowUnchecked) { $evaluateArgs += "--allow-unchecked" }
    if ($SkipHosted) { $evaluateArgs += "--skip-hosted" }
    Add-Step "evaluate" $runEvaluate $(if ($runEvaluate) { "compare base, fine-tuned and hosted model on the hand-checked rows" } elseif ($AllowUnchecked) { "output\comparison.json exists" } else { "output\comparison.json exists and is not provisional" }) `
        "15 to 30 min (two local models on the test rows, about 70 hosted calls)" $evaluateArgs
}
else {
    Add-Step "evaluate" $false "not part of the default run: start it with -Evaluate after the hand-checking" "-"
}

if ($SetupOnly) {
    foreach ($step in $steps) {
        if ($step.Name -ne "setup") { $step.Run = $false; $step.Why = "-SetupOnly: only the environment is installed" }
    }
}

Write-Host ""
Write-Host "Fine-tuning pipeline: plan (durations are rough estimates, not measurements)"
foreach ($step in $steps) {
    $mark = if ($step.Run) { "RUN " } else { "skip" }
    Write-Host ("  [{0}] {1,-14} {2}" -f $mark, $step.Name, $step.Why)
    if ($step.Run) { Write-Host ("         {0,-14} expected: {1}" -f "", $step.Duration) }
}
Write-Host ""

# --------------------------------------------------------------------------- checks before anything runs

$problems = @()
$buildStep = $steps | Where-Object { $_.Name -eq "build dataset" }
if (-not $haveDataset -and -not $BuildDataset -and -not $SetupOnly) {
    $problems += "data\all.jsonl is missing. Building it calls a hosted model and costs money, so it is never done by default. Start again with: -BuildDataset -CostCapUsd <usd> -Snapshot <cards.jsonl.gz>"
}
if ($buildStep.Run) {
    if ($CostCapUsd -le 0) { $problems += "-BuildDataset needs -CostCapUsd with a value above 0" }
    if (-not $Snapshot -and -not $KbUrl) { $problems += "-BuildDataset needs -Snapshot <file> or -KbUrl <url>" }
    if ($Snapshot -and -not (Test-Path -LiteralPath $Snapshot)) { $problems += "the snapshot was not found: $Snapshot" }
    if (-not $env:OPENROUTER_API_KEY) { $problems += "-BuildDataset needs OPENROUTER_API_KEY set in this shell (it is never read from a file)" }
}
$evaluateStep = $steps | Where-Object { $_.Name -eq "evaluate" }
if ($evaluateStep.Run -and -not $SkipHosted -and -not $env:OPENROUTER_API_KEY) {
    $problems += "-Evaluate compares with the hosted model and needs OPENROUTER_API_KEY in this shell (or pass -SkipHosted)"
}
if ($problems.Count -gt 0) {
    foreach ($problem in $problems) { Write-Host "ERROR: $problem" }
    exit 2
}
if ($DryRun) {
    Write-Host "Dry run: nothing was installed, written or run."
    exit 0
}

# --------------------------------------------------------------------------- run

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONPATH = Join-Path $JobDir "src"

# Ask Windows not to go to sleep while this script runs (no setting is changed; it ends with the process).
try {
    if (-not ("IvFinetune.Power" -as [type])) {
        Add-Type -Namespace IvFinetune -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);'
    }
    [void][IvFinetune.Power]::SetThreadExecutionState([uint32]"0x80000001")
}
catch { Write-Host "note: could not ask Windows to stay awake; check the sleep settings before leaving the machine." }

Write-Log ("run_all.ps1 started {0}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
Write-Log "log: $LogFile"
$started = Get-Date

foreach ($step in $steps) {
    if (-not $step.Run) {
        Write-Log ("=== {0}: skipped ({1})" -f $step.Name, $step.Why)
        continue
    }
    Write-Log ""
    Write-Log ("=== {0}: started {1} (expected: {2})" -f $step.Name, (Get-Date -Format "HH:mm:ss"), $step.Duration)
    $stepStarted = Get-Date

    if ($step.Name -eq "setup") {
        if (-not (Test-Path -LiteralPath $Py)) {
            if (Get-Command py -ErrorAction SilentlyContinue) { $code = Invoke-Logged "py" @("-3.12", "-m", "venv", $VenvDir) }
            else { $code = Invoke-Logged "python" @("-m", "venv", $VenvDir) }
            if ($code -ne 0) { Stop-Run "the virtual environment could not be created (Python 3.12 is needed)" $code }
        }
        $code = Invoke-Logged $Py @("-c", "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)")
        if ($code -ne 0) { Stop-Run "jobs\finetune\.venv is not Python 3.12: delete the folder and start again with Python 3.12 installed" $code }
        $code = Invoke-Logged $Py @("-m", "pip", "install", "torch==$TorchVersion", "--index-url", $TorchIndex)
        if ($code -ne 0) { Stop-Run "PyTorch could not be installed" $code }
        $code = Invoke-Logged $Py @("-m", "pip", "install", "-r", $Requirements)
        if ($code -ne 0) { Stop-Run "requirements-train.txt could not be installed" $code }
        Set-Content -LiteralPath $InstallMark -Value (Get-RequirementsHash) -Encoding ASCII
    }
    else {
        $code = Invoke-Logged $Py $step.Arguments
        if ($code -ne 0) { Stop-Run ("step '{0}' failed with exit code {1}" -f $step.Name, $code) $code }
    }
    Write-Log ("=== {0}: finished in {1:n1} min" -f $step.Name, ((Get-Date) - $stepStarted).TotalMinutes)
}

Write-Log ""
Write-Log ("All steps finished in {0:n1} min." -f ((Get-Date) - $started).TotalMinutes)
if (-not $Evaluate -and -not $SetupOnly) {
    Write-Log "Next: fill jobs\finetune\review\review_sheet.csv, run 'python -m iv_finetune.review import --sheet <file>', then this script with -Evaluate."
}
Write-Log "log: $LogFile"
exit 0
