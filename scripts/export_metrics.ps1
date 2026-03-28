param(
    [string]$AppEnv = "local"
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& "$scriptDir\invoke_python.ps1" -AppEnv $AppEnv "scripts/export_metrics.py"
