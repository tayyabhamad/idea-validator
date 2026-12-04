<#
.SYNOPSIS
  Puts the two llama.cpp tools the fine-tuning export needs into tools\llama.cpp (not committed).

.DESCRIPTION
  The export step (jobs\finetune, python -m iv_finetune.export) turns the merged model into a
  GGUF file with two llama.cpp tools:
    convert_hf_to_gguf.py   from the llama.cpp source tree, with its gguf-py folder
    llama-quantize.exe      from the Windows CPU build of the same release

  This script downloads both for one pinned release from github.com/ggml-org/llama.cpp, checks
  the SHA-256 of the binary archive against the value the release page publishes, and lays them
  out as:
    tools\llama.cpp\convert_hf_to_gguf.py
    tools\llama.cpp\gguf-py\
    tools\llama.cpp\bin\llama-quantize.exe
    tools\llama.cpp\VERSION

  Running it again does nothing when that release is already there. -Force downloads it again.
  Use the folder with:  jobs\finetune\run_all.ps1 -LlamaCppDir tools\llama.cpp

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup_llama_cpp.ps1
#>
[CmdletBinding()]
param(
    [switch]$Force
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

# One release, pinned. To move to a newer one, change the tag and the hash together
# (the hash is the "digest" of the asset on the release page).
$Tag = "b12994"
$ZipName = "llama-$Tag-bin-win-cpu-x64.zip"
$ZipSha256 = "6e036bad6fff3c8938a4059687501259628d707bfaeb5ab2ea5782020b4ead45"
$ZipUrl = "https://github.com/ggml-org/llama.cpp/releases/download/$Tag/$ZipName"
$SourceUrl = "https://github.com/ggml-org/llama.cpp/archive/refs/tags/$Tag.tar.gz"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Target = Join-Path $RepoRoot "tools\llama.cpp"
$VersionFile = Join-Path $Target "VERSION"
$Convert = Join-Path $Target "convert_hf_to_gguf.py"
$Quantize = Join-Path $Target "bin\llama-quantize.exe"

function Stop-Setup {
    param([string]$Message)
    Write-Host "ERROR: $Message"
    exit 1
}

function Get-File {
    param([string]$Url, [string]$OutFile)
    Write-Host "downloading $Url"
    & curl.exe --location --fail --silent --show-error --retry 3 --output $OutFile $Url
    if ($LASTEXITCODE -ne 0) { Stop-Setup "download failed: $Url" }
}

$installed = (Test-Path -LiteralPath $VersionFile) -and (Test-Path -LiteralPath $Convert) -and
    (Test-Path -LiteralPath $Quantize) -and
    (([string](Get-Content -LiteralPath $VersionFile -Raw)).Trim() -eq $Tag)
if ($installed -and -not $Force) {
    Write-Host "llama.cpp $Tag is already in $Target"
    exit 0
}

foreach ($tool in @("curl.exe", "tar.exe")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Stop-Setup "$tool was not found (it ships with Windows 10 and later)" }
}

$Work = Join-Path ([System.IO.Path]::GetTempPath()) ("iv-llama-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $Work | Out-Null
try {
    # --- the binary archive, checked against the published hash before anything is unpacked
    $zip = Join-Path $Work $ZipName
    Get-File $ZipUrl $zip
    $hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -ne $ZipSha256) { Stop-Setup "SHA-256 of $ZipName is $hash, expected $ZipSha256. Nothing was installed." }
    Write-Host "SHA-256 matches: $ZipName"
    $binWork = Join-Path $Work "bin"
    Expand-Archive -LiteralPath $zip -DestinationPath $binWork -Force
    $found = Get-ChildItem -LiteralPath $binWork -Recurse -Filter "llama-quantize.exe" | Select-Object -First 1
    if ($null -eq $found) { Stop-Setup "llama-quantize.exe is not in $ZipName" }

    # --- the source tree of the same release, for the conversion script and gguf-py
    $tarball = Join-Path $Work "source.tar.gz"
    Get-File $SourceUrl $tarball
    $sourceWork = Join-Path $Work "source"
    New-Item -ItemType Directory -Force -Path $sourceWork | Out-Null
    & tar.exe -xzf $tarball -C $sourceWork --strip-components=1
    if ($LASTEXITCODE -ne 0) { Stop-Setup "the source archive could not be unpacked" }
    if (-not (Test-Path -LiteralPath (Join-Path $sourceWork "convert_hf_to_gguf.py"))) {
        Stop-Setup "convert_hf_to_gguf.py is not in the source archive of $Tag"
    }

    # --- lay it out
    if (Test-Path -LiteralPath $Target) { Remove-Item -LiteralPath $Target -Recurse -Force }
    New-Item -ItemType Directory -Force -Path (Join-Path $Target "bin") | Out-Null
    Copy-Item -Path (Join-Path $found.DirectoryName "*") -Destination (Join-Path $Target "bin") -Recurse -Force
    # The script, its library, and whatever sits beside the script that it may import or read.
    foreach ($name in @("convert_hf_to_gguf.py", "convert_lora_to_gguf.py", "gguf-py", "conversion", "requirements", "models", "LICENSE")) {
        $item = Join-Path $sourceWork $name
        if (Test-Path -LiteralPath $item) { Copy-Item -LiteralPath $item -Destination $Target -Recurse -Force }
    }
    Set-Content -LiteralPath $VersionFile -Value $Tag -Encoding ASCII
}
finally {
    Remove-Item -LiteralPath $Work -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not (Test-Path -LiteralPath $Convert) -or -not (Test-Path -LiteralPath $Quantize)) {
    Stop-Setup "the tools are not where they should be in $Target"
}
Write-Host "llama.cpp $Tag is ready in $Target"
Write-Host "use it with: jobs\finetune\run_all.ps1 -LlamaCppDir tools\llama.cpp"
exit 0
