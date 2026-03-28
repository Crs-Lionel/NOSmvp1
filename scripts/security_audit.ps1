$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "venv\Scripts\python.exe"
$script = Join-Path $root "scripts\security_audit.py"

if (-not (Test-Path $python)) {
    throw "Virtual environment Python not found at $python"
}

& $python $script
