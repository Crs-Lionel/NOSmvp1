param(
    [string]$AppEnv = "dev"
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& "$scriptDir\invoke_python.ps1" -AppEnv $AppEnv "scripts/postgres_smoke_test.py"
