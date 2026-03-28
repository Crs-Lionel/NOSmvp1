param(
    [string]$AppEnv = "local"
)

& (Join-Path $PSScriptRoot "invoke_python.ps1") -ScriptPath "scripts\run_pipeline.py" -AppEnv $AppEnv
