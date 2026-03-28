$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Virtual environment Python not found at $python"
}

Push-Location $root
try {
    $targets = @(
        "dashboard.py",
        "scripts\run_pipeline.py"
    )

    $appFiles = Get-ChildItem -Path (Join-Path $root "app") -Recurse -Filter *.py | ForEach-Object {
        $_.FullName.Substring($root.Length + 1)
    }

    $allTargets = $targets + $appFiles

    & $python -m py_compile @allTargets
    Write-Host "Syntax check passed for $($allTargets.Count) Python files."
}
finally {
    Pop-Location
}
