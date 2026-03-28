param(
    [string]$AppEnv = "local"
)

& (Join-Path $PSScriptRoot "invoke_python.ps1") -ScriptPath "scripts\health_check.py" -AppEnv $AppEnv
