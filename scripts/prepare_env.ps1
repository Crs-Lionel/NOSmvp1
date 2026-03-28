param(
    [ValidateSet("local", "dev", "prod")]
    [string]$AppEnv = "local"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root ".env.$AppEnv.example"
$target = Join-Path $root ".env.$AppEnv"

if (-not (Test-Path $source)) {
    throw "Template not found at $source"
}

Copy-Item $source $target -Force
Write-Host "Prepared $target from $source"
