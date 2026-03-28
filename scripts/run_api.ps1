param(
    [string]$AppEnv = "local"
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& "$scriptDir\invoke_python.ps1" -AppEnv $AppEnv -ScriptPath "scripts\run_api.py"
