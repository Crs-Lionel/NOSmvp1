param(
    [Parameter(Mandatory = $true)]
    [string]$ScriptPath,

    [string]$AppEnv = "local"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "venv\Scripts\python.exe"
$script = Join-Path $root $ScriptPath

if (-not (Test-Path $python)) {
    throw "Virtual environment Python not found at $python"
}

if (-not (Test-Path $script)) {
    throw "Script not found at $script"
}

$env:APP_ENV = $AppEnv
& $python $script
