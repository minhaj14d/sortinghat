# Repair common broken-package issues in the project venv.
# Run from repo root:  .\scripts\repair_venv.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    Write-Error "No .venv found. Create one: python -m venv .venv"
}

Write-Host "Using: $Python"
& $Python -m ensurepip --upgrade 2>$null
& $Python -m pip install --upgrade pip wheel
& $Python -m pip install --force-reinstall "packaging>=24.0,<26" "typing-extensions>=4.12"
& $Python -m pip install -e $Root
& $Python -c "from packaging import version; from typing_extensions import TypeAlias; print('OK: packaging + typing_extensions')"
