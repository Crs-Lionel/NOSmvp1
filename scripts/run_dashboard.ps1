param(
    [string]$AppEnv = "local"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "venv\Scripts\python.exe"
$streamlit = Join-Path $root "venv\Scripts\streamlit.exe"
$dashboard = Join-Path $root "dashboard.py"

if (-not (Test-Path $python)) {
    throw "Virtual environment Python not found at $python"
}

if (-not (Test-Path $streamlit)) {
    & $python -m pip install streamlit
}

$env:APP_ENV = $AppEnv
& $streamlit run $dashboard
