<#
.SYNOPSIS
  Turn the team's hand work into results: the model comparison, the verdict evaluation, the
  threshold tuning and the report.

.DESCRIPTION
  STARTED BY HAND, after the people have done their part:

    a. jobs\finetune\review\review_sheet.csv   at least 60 rows checked (reviewer id R1 or R2 filled in)
    b. eval\labelled\sheets\labels_L1.csv      every row has a verdict, filled by labeller L1 alone
       eval\labelled\sheets\labels_L2.csv      the same for labeller L2
                                               (other ids with -Labellers, for example A1,A2 for the
                                               sheets the AI passes filled; see eval\labelled\README.md)
       eval\labelled\sheets\disagreements.csv  after the two have settled their differences together
                                               (this script writes it the first time; see step 3)

  Steps, in this order. Each one stops the script when it fails, and the message says what to do.

    1. review import    applies the checked review sheet to the fine-tuning data
    2. comparison       base model vs fine-tuned vs hosted model on the checked rows
                        (jobs\finetune\run_all.ps1 -Evaluate; laptop GPU, about 70 hosted calls)
    3. labels import    merges the two labelling sheets into eval\labelled\ideas.jsonl. When the
                        labellers disagree on some ideas it writes disagreements.csv and stops:
                        fill resolved_verdict and resolution_note together, then start again.
    4. evaluation       every labelled idea through the running system (cluster must be up),
                        written to eval\results\<time>.json. -UpdateBaseline also stores it as
                        eval\results\baseline.json; look at the numbers first.
    5. tuning           recomputes the verdicts for a grid of thresholds and weight presets from
                        that results file (no service is called). config\verdict.yaml is NOT
                        changed: copy the chosen values by hand if you agree with them.
    6. report           docs\report\build.py

  The OpenRouter key is read from .env (not committed) into this process only and never printed.
  Everything is logged to logs\after-labels-<time>.log.

.PARAMETER BaseUrl
  The gateway as this machine reaches it. Default http://localhost:8081/api (the k3d ingress).
.PARAMETER Labellers
  The two labeller ids whose sheets are merged (labels_<id>.csv). Default L1, L2.
.PARAMETER From
  Start at this step (1 to 6), for example 4 after fixing the cluster.
.PARAMETER UpdateBaseline
  Store the evaluation run as eval\results\baseline.json.
.PARAMETER Approve
  Approve the deep-search prompts during the evaluation instead of declining them.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\after_labels.ps1
#>
param(
    [string]$BaseUrl = "http://localhost:8081/api",
    [ValidateCount(2, 2)][string[]]$Labellers = @("L1", "L2"),
    [ValidateRange(1, 6)][int]$From = 1,
    [switch]$UpdateBaseline,
    [switch]$Approve
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
$Py = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$FtPy = Join-Path $RepoRoot "jobs\finetune\.venv\Scripts\python.exe"
$ReviewSheet = Join-Path $RepoRoot "jobs\finetune\review\review_sheet.csv"
$Sheets = Join-Path $RepoRoot "eval\labelled\sheets"
$Disagreements = Join-Path $Sheets "disagreements.csv"
$Results = Join-Path $RepoRoot "eval\results"
$LogDir = Join-Path $RepoRoot "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("after-labels-{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"

function Write-Log {
    param([string]$Text = "")
    Write-Host $Text
    Add-Content -LiteralPath $LogFile -Value $Text -Encoding UTF8
}

function Invoke-Step {
    # Runs a program, copies its output to the console and the log, stops the script on failure.
    param([string]$Name, [string]$Exe, [string[]]$Arguments, [string]$OnFailure)
    Write-Log ""
    Write-Log ("=== {0}: started {1}" -f $Name, (Get-Date -Format "HH:mm:ss"))
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Exe @Arguments 2>&1 | ForEach-Object { Write-Log "$_" }
        $code = $LASTEXITCODE
    }
    finally { $ErrorActionPreference = $previous }
    Write-Log ("=== {0}: exit {1}" -f $Name, $code)
    if ($code -ne 0) {
        Write-Log "STOPPED at $Name. $OnFailure"
        Write-Log "Start again from this step with: -From $script:Step"
        exit $code
    }
}

function Read-EnvValue {
    param([string]$Name)
    $file = Join-Path $RepoRoot ".env"
    if (-not (Test-Path -LiteralPath $file)) { return "" }
    foreach ($line in Get-Content -LiteralPath $file -Encoding UTF8) {
        if ($line -match "^\s*$([regex]::Escape($Name))\s*=\s*(.*)$") { return $Matches[1].Trim().Trim('"').Trim("'") }
    }
    return ""
}

function Get-FilledRows {
    # Rows of a CSV sheet whose column has a value.
    param([string]$Path, [string]$Column)
    if (-not (Test-Path -LiteralPath $Path)) { return -1 }
    return @(Import-Csv -LiteralPath $Path -Encoding UTF8 | Where-Object { "$($_.$Column)".Trim() }).Count
}

Write-Log ("after_labels.ps1 started {0}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
if (-not $env:OPENROUTER_API_KEY) { $env:OPENROUTER_API_KEY = Read-EnvValue "OPENROUTER_API_KEY" }
foreach ($exe in @($Py, $FtPy)) {
    if (-not (Test-Path -LiteralPath $exe)) { Write-Log "missing: $exe (see README.md)"; exit 2 }
}

# --- 1. review import ---------------------------------------------------------------------
$script:Step = 1
if ($From -le 1) {
    $checked = Get-FilledRows $ReviewSheet "reviewer"
    Write-Log "review sheet: $checked rows with a reviewer id"
    if ($checked -lt 60) { Write-Log "STOPPED: at least 60 rows of $ReviewSheet need a reviewer id (R1 or R2)."; exit 1 }
    $env:PYTHONPATH = Join-Path $RepoRoot "jobs\finetune\src"
    Invoke-Step "review import" $FtPy @("-m", "iv_finetune.review", "import", "--sheet", $ReviewSheet) "Fix the rows the message names in the sheet."
}

# --- 2. model comparison ------------------------------------------------------------------
$script:Step = 2
if ($From -le 2) {
    Invoke-Step "comparison" "powershell.exe" @("-ExecutionPolicy", "Bypass", "-File", (Join-Path $RepoRoot "jobs\finetune\run_all.ps1"), "-Evaluate") "See jobs\finetune\logs for the step's own log."
}

# --- 3. labels import ---------------------------------------------------------------------
$script:Step = 3
if ($From -le 3) {
    $env:PYTHONPATH = "$(Join-Path $RepoRoot 'jobs\evaluation\src');$(Join-Path $RepoRoot 'libs\common')"
    $importArgs = @("-m", "iv_evaluation.labelling", "import", "--a", (Join-Path $Sheets ("labels_{0}.csv" -f $Labellers[0])), "--b", (Join-Path $Sheets ("labels_{0}.csv" -f $Labellers[1])))
    if (Test-Path -LiteralPath $Disagreements) {
        $resolved = Get-FilledRows $Disagreements "resolved_verdict"
        Write-Log "disagreements.csv exists, $resolved rows resolved"
        if ($resolved -gt 0) { $importArgs += @("--resolved", $Disagreements) }
    }
    Invoke-Step "labels import" $Py $importArgs "Every row of both sheets needs a verdict. Where the labellers differ, fill resolved_verdict and resolution_note in eval\labelled\sheets\disagreements.csv together, then start again with -From 3."
}

# --- 4. evaluation ------------------------------------------------------------------------
$script:Step = 4
if ($From -le 4) {
    $env:PYTHONPATH = "$(Join-Path $RepoRoot 'jobs\evaluation\src');$(Join-Path $RepoRoot 'libs\common')"
    $evalArgs = @("-m", "iv_evaluation.run", "--base-url", $BaseUrl, "--out", $Results, "--exit-zero")
    if ($UpdateBaseline) { $evalArgs += "--update-baseline" }
    if ($Approve) { $evalArgs += "--approve" }
    Invoke-Step "evaluation" $Py $evalArgs "Is the cluster up? Start it with: wsl bash scripts/cluster_up.sh, then: bash scripts/smoke_test.sh"
}

# --- 5. tuning ----------------------------------------------------------------------------
$script:Step = 5
if ($From -le 5) {
    $env:PYTHONPATH = "$(Join-Path $RepoRoot 'jobs\evaluation\src');$(Join-Path $RepoRoot 'libs\common');$(Join-Path $RepoRoot 'services\verdict\src')"
    Invoke-Step "tuning" $Py @("-m", "iv_evaluation.tune", "--out", (Join-Path $Results "tuning.json")) "The tuning reads the newest results file in eval\results."
}

# --- 6. report ----------------------------------------------------------------------------
$script:Step = 6
Invoke-Step "report" $Py @((Join-Path $RepoRoot "docs\report\build.py")) "See the message above."

Write-Log ""
Write-Log "Done. Look at eval\results\ (the newest run and tuning.json), jobs\finetune\results\comparison.md,"
Write-Log "and docs\report\out\report.pdf. Commit eval\labelled\ideas.jsonl, eval\labelled\sheets\, the review"
Write-Log "sheet, the results files and, once you agree with it, eval\results\baseline.json."
