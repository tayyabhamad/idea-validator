<#
.SYNOPSIS
  The one long run of the project: collect the data, then build the dataset and fine-tune.

.DESCRIPTION
  STARTED BY HAND by the project owner, before leaving the laptop on overnight. Nothing in this
  repository calls this script: no hook, no CI step, no Jenkins stage.

  Steps, in this order (each one is skipped when its result is already there):

    1. checks        the key, WSL, the cluster, Python 3.12, the GPU, llama.cpp, free disk space.
                     Nothing long starts unless every check passes.
    2. collect       inside WSL, on the k3d cluster (started first if it is stopped):
                     bash scripts/collect_data.sh
                     the scouts (Hacker News, GitHub, YC), then ingestion (cards, chunks,
                     embeddings), then the snapshot data\kb\cards.jsonl.gz
                     Skipped when the snapshot exists (use -Recollect to do it again).
                     Then the cluster is stopped (its data is kept) so that the fine-tuning has
                     the laptop's memory. Start it again with: wsl bash scripts/cluster_up.sh
    3. fine-tune    on the laptop GPU: jobs\finetune\run_all.ps1 -BuildDataset ...
                     draft labels from the hosted model (stops at -CostCapUsd), reserve the rows
                     for hand-checking, split, train the LoRA adapter, merge, write the GGUF.

  If collecting ends below the course minimum (1,500 product cards from 3 sources) but a snapshot
  was written, the fine-tuning still runs on what there is, and this script ends with exit code 3
  so the shortfall is not missed.

  The OpenRouter key is read from .env in the repository root (not committed) into this process
  only. It is not printed and not written to the log.

  Everything is written to logs\overnight-<timestamp>.log. Starting the script again continues
  where the last run stopped.

.PARAMETER CostCapUsd
  Most that drafting the labels may cost. Default 0.50.
.PARAMETER SkipCollect
  Do not collect: use the snapshot that exists (the script stops if there is none).
.PARAMETER Recollect
  Collect again even though a snapshot exists.
.PARAMETER KeepCluster
  Leave the cluster running during the fine-tuning (safe only with more than 16 GB of memory).
.PARAMETER DryRun
  Run the checks, print the plan, and stop. Nothing long is started.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\overnight.ps1 -DryRun
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\overnight.ps1
#>
[CmdletBinding()]
param(
    [double]$CostCapUsd = 0.50,
    [switch]$SkipCollect,
    [switch]$Recollect,
    [switch]$KeepCluster,
    [switch]$DryRun
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $RepoRoot ".env"
$Snapshot = Join-Path $RepoRoot "data\kb\cards.jsonl.gz"
$StatsFile = Join-Path $RepoRoot "data\kb\stats.json"
$LlamaDir = Join-Path $RepoRoot "tools\llama.cpp"
$RunAll = Join-Path $RepoRoot "jobs\finetune\run_all.ps1"
$FinetuneOutput = Join-Path $RepoRoot "jobs\finetune\output"
$LogDir = Join-Path $RepoRoot "logs"
$LogFile = Join-Path $LogDir ("overnight-{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
$MinFreeGb = 25

# The repository as WSL sees it: E:\a b\c -> /mnt/e/a b/c
$WslRepo = "/mnt/" + $RepoRoot.Substring(0, 1).ToLowerInvariant() + ($RepoRoot.Substring(2) -replace "\\", "/")

# WSL stops when nothing uses it, and the k3d cluster stops with it. cluster_up.sh starts a
# stopped cluster and waits until it is usable; it changes nothing when the cluster is running.
$StartCluster = "{ bash scripts/cluster_up.sh > /tmp/iv-cluster-up.log 2>&1 || { tail -n 20 /tmp/iv-cluster-up.log; false; }; }"

# --------------------------------------------------------------------------- helpers

function Write-Log {
    param([string]$Text = "")
    Write-Host $Text
    if (-not $DryRun) { Add-Content -LiteralPath $LogFile -Value $Text -Encoding UTF8 }
}

function Invoke-Logged {
    # Runs a program, copies every output line to the console and the log, returns its exit code.
    param([string]$Exe, [string[]]$Arguments)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"   # a line on stderr is output here, not an error
    try {
        & $Exe @Arguments 2>&1 | ForEach-Object {
            $line = "$_"
            Write-Host $line
            if (-not $DryRun) { Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8 }
        }
        return $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previous
    }
}

function Invoke-Wsl {
    # Runs one bash command line in the repository folder inside WSL.
    param([string]$Command)
    return (Invoke-Logged "wsl.exe" @("-e", "bash", "-lc", "cd '$WslRepo' && $Command"))
}

function Read-EnvValue {
    # The value of one KEY=VALUE line of .env, without quotes. Empty when missing.
    param([string]$Name)
    if (-not (Test-Path -LiteralPath $EnvFile)) { return "" }
    foreach ($line in Get-Content -LiteralPath $EnvFile -Encoding UTF8) {
        if ($line -match "^\s*$([regex]::Escape($Name))\s*=\s*(.*)$") {
            return $Matches[1].Trim().Trim('"').Trim("'")
        }
    }
    return ""
}

function Get-FreeGb {
    param([string]$Path)
    $drive = (Get-Item -LiteralPath $Path).PSDrive
    return [math]::Round($drive.Free / 1GB, 1)
}

# --------------------------------------------------------------------------- 1. checks

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
if (-not $DryRun) { New-Item -ItemType Directory -Force -Path $LogDir | Out-Null }

Write-Log ("overnight.ps1 started {0}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
Write-Log ""
Write-Log "=== checks"

$haveSnapshot = Test-Path -LiteralPath $Snapshot
$collect = -not $SkipCollect -and ($Recollect -or -not $haveSnapshot)
$problems = @()

if ($CostCapUsd -le 0) { $problems += "-CostCapUsd must be above 0" }

if (-not $env:OPENROUTER_API_KEY) { $env:OPENROUTER_API_KEY = Read-EnvValue "OPENROUTER_API_KEY" }
if ($env:OPENROUTER_API_KEY) { Write-Log "  ok    OpenRouter key found" }
else { $problems += "OPENROUTER_API_KEY is not set and not in $EnvFile" }

if ($SkipCollect -and -not $haveSnapshot) { $problems += "-SkipCollect was given but there is no snapshot at $Snapshot" }

if ($collect) {
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { $problems += "wsl.exe was not found" }
    else {
        $code = Invoke-Wsl "$StartCluster && bash scripts/collect_data.sh --check"
        if ($code -eq 0) { Write-Log "  ok    the cluster is ready for collecting" }
        else { $problems += "the cluster is not ready (see the lines above). Start it in WSL: bash scripts/cluster_up.sh, then bash scripts/deploy.sh <tag>" }
    }
}
else {
    Write-Log "  ok    snapshot exists, collecting is skipped: $Snapshot"
}

$pythonOk = $false
if (Get-Command py -ErrorAction SilentlyContinue) {
    $previous = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    & py -3.12 -c "import sys" 2>$null | Out-Null
    $pythonOk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $previous
}
if ($pythonOk -or (Test-Path -LiteralPath (Join-Path $RepoRoot "jobs\finetune\.venv\Scripts\python.exe"))) { Write-Log "  ok    Python 3.12" }
else { $problems += "Python 3.12 was not found (py -3.12)" }

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $previous = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $gpu = (& nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader 2>$null | Select-Object -First 1)
    $ErrorActionPreference = $previous
    if ($gpu) { Write-Log "  ok    GPU: $gpu" } else { $problems += "nvidia-smi did not report a GPU" }
}
else { $problems += "nvidia-smi was not found: the NVIDIA driver is needed for training" }

$code = Invoke-Logged "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $PSScriptRoot "setup_llama_cpp.ps1"))
if ($code -eq 0) { Write-Log "  ok    llama.cpp tools" }
else { $problems += "the llama.cpp tools could not be set up (scripts\setup_llama_cpp.ps1)" }

$freeRepo = Get-FreeGb $RepoRoot
$freeHome = Get-FreeGb $env:USERPROFILE
if ($freeRepo -ge $MinFreeGb) { Write-Log "  ok    $freeRepo GB free on the repository drive" }
else { $problems += "only $freeRepo GB free on the repository drive, $MinFreeGb GB are needed (model files and checkpoints)" }
if ($freeHome -lt 10) { $problems += "only $freeHome GB free on the drive of $env:USERPROFILE, 10 GB are needed (the model download cache)" }

Write-Log ""
Write-Log "=== plan (durations are rough estimates)"
if ($collect) {
    Write-Log "  [RUN ] collect     scouts 30 to 60 min, ingestion 30 min to 2 h, then the snapshot"
}
else {
    Write-Log "  [skip] collect     the snapshot exists"
}
Write-Log "  [RUN ] fine-tune   label drafts 40 to 90 min (at most `$$CostCapUsd), training 10 to 40 min, export 10 to 20 min"
Write-Log "                     steps whose results exist are skipped (jobs\finetune\run_all.ps1 prints its own plan)"
Write-Log ""

if ($problems.Count -gt 0) {
    foreach ($problem in $problems) { Write-Log "ERROR: $problem" }
    Write-Log "Nothing was started."
    exit 2
}
if ($DryRun) {
    Write-Host "Dry run: the checks passed, nothing long was started."
    exit 0
}

# Ask Windows not to go to sleep while this script runs (no setting is changed; it ends with the process).
try {
    if (-not ("IvOvernight.Power" -as [type])) {
        Add-Type -Namespace IvOvernight -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);'
    }
    [void][IvOvernight.Power]::SetThreadExecutionState([uint32]"0x80000001")
}
catch { Write-Log "note: could not ask Windows to stay awake; check the sleep settings before leaving the machine." }

$started = Get-Date
$shortfall = $false

# --------------------------------------------------------------------------- 2. collect

if ($collect) {
    Write-Log ("=== collect: started {0}" -f (Get-Date -Format "HH:mm:ss"))
    $stepStarted = Get-Date
    if ($Recollect -and $haveSnapshot) { Remove-Item -LiteralPath $Snapshot -Force }
    $code = Invoke-Wsl "$StartCluster && bash scripts/collect_data.sh"
    Write-Log ("=== collect: exit code {0} after {1:n1} min" -f $code, ((Get-Date) - $stepStarted).TotalMinutes)
    if (-not (Test-Path -LiteralPath $Snapshot)) {
        Write-Log "FAILED: collecting wrote no snapshot. The fine-tuning was not started."
        Write-Log "log: $LogFile"
        exit 1
    }
    if ($code -ne 0) {
        $shortfall = $true
        Write-Log "WARNING: collecting ended below the course minimum. The fine-tuning runs on the snapshot that was written."
    }
}
else {
    Write-Log "=== collect: skipped (the snapshot exists)"
}

# --------------------------------------------------------------------------- free the memory

# The cluster may hold up to 8 GB of this 16 GB laptop, and merging the adapter into the base model
# needs about 6 GB by itself. So the cluster is stopped (not deleted: its data stays on its volumes)
# before the fine-tuning starts. Only this project's k3d cluster is stopped, no other container.
if ($KeepCluster) {
    Write-Log "=== cluster: left running (-KeepCluster)"
}
else {
    Write-Log "=== cluster: stopping it to free memory for the fine-tuning (start it again: wsl bash scripts/cluster_up.sh)"
    $code = Invoke-Wsl 'source scripts/lib.sh && k3d cluster stop "$CLUSTER"'
    if ($code -ne 0) { Write-Log "WARNING: the cluster did not stop (exit code $code). The fine-tuning starts anyway." }
}

# --------------------------------------------------------------------------- 3. fine-tune

Write-Log ""
Write-Log ("=== fine-tune: started {0}" -f (Get-Date -Format "HH:mm:ss"))
$stepStarted = Get-Date
$arguments = @(
    "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $RunAll,
    "-BuildDataset",
    "-CostCapUsd", $CostCapUsd.ToString([System.Globalization.CultureInfo]::InvariantCulture),
    "-Snapshot", $Snapshot,
    "-LlamaCppDir", $LlamaDir
)
$code = Invoke-Logged "powershell.exe" $arguments
Write-Log ("=== fine-tune: exit code {0} after {1:n1} min" -f $code, ((Get-Date) - $stepStarted).TotalMinutes)

# --------------------------------------------------------------------------- summary

Write-Log ""
Write-Log ("=== finished {0}, {1:n1} h in all" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), ((Get-Date) - $started).TotalHours)
if (Test-Path -LiteralPath $StatsFile) { Write-Log "knowledge base numbers: $StatsFile" }
$latestFile = Join-Path $FinetuneOutput "latest.json"
if (Test-Path -LiteralPath $latestFile) {
    try {
        $latest = Get-Content -LiteralPath $latestFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if (($latest.PSObject.Properties.Name -contains "gguf") -and (Test-Path -LiteralPath $latest.gguf)) {
            Write-Log ("model file: {0} ({1:n0} MB)" -f $latest.gguf, ((Get-Item -LiteralPath $latest.gguf).Length / 1MB))
        }
    }
    catch { }
}
Write-Log "review sheet to hand-check: jobs\finetune\review\review_sheet.csv"
if (-not $KeepCluster) { Write-Log "the cluster is stopped; start it again with: wsl bash scripts/cluster_up.sh" }
Write-Log "log: $LogFile"

if ($code -ne 0) {
    Write-Log "FAILED: the fine-tuning step stopped (exit code $code). Start this script again to continue from that step."
    exit $code
}
if ($shortfall) {
    Write-Log "DONE, but the knowledge base is below the course minimum (see $StatsFile)."
    exit 3
}
Write-Log "DONE."
exit 0
