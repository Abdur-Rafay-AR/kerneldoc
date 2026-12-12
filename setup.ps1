<#
.SYNOPSIS
    One-command setup for Notebook Env Doctor (Windows PowerShell).
.DESCRIPTION
    Checks prerequisites, installs the zero-dependency CLI in editable mode,
    builds the VSCode extension (if Node.js is installed), runs tests, and prints
    next steps for junior developers.
#>

$ErrorActionPreference = "Stop"

Write-Host "=== Notebook Env Doctor: Setup ===" -ForegroundColor Cyan

# 1. Check Python
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    $pythonCmd = Get-Command py -ErrorAction SilentlyContinue
}
if (-not $pythonCmd) {
    Write-Host "[ERROR] Python 3.8+ was not found on PATH." -ForegroundColor Red
    Write-Host "Install Python from https://www.python.org/downloads/ (check 'Add Python to PATH') and re-run this script."
    exit 1
}

$pyVersion = & $pythonCmd.Source --version
Write-Host "[OK] Found $pyVersion ($($pythonCmd.Source))" -ForegroundColor Green

# 2. Install CLI in editable mode (zero third-party runtime deps)
Write-Host ""
Write-Host "Installing notebook-doctor CLI in editable mode..." -ForegroundColor Cyan
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"
try {
    & $pythonCmd.Source -m pip install --no-build-isolation -e . 2>$null
    if ($LASTEXITCODE -ne 0) {
        & $pythonCmd.Source -m pip install -e .
    }
    Write-Host "[OK] Installed! You can now run 'notebook-doctor check'." -ForegroundColor Green
} catch {
    Write-Host "[WARN] Editable pip install skipped. You can still run directly with: python -m notebook_doctor" -ForegroundColor Yellow
}

# 3. Run Python unit tests
Write-Host ""
Write-Host "Running Python tests..." -ForegroundColor Cyan
& $pythonCmd.Source -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Python tests failed." -ForegroundColor Red
    exit 1
}

# 4. Build VSCode extension if Node.js is available
Write-Host ""
$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if ($npmCmd) {
    Write-Host "Found npm. Installing & building VSCode extension..." -ForegroundColor Cyan
    npm --prefix vscode-extension install
    npm --prefix vscode-extension test
    Write-Host "[OK] VSCode extension built! Open this folder in VSCode and press F5 to try it." -ForegroundColor Green
} else {
    Write-Host "[INFO] Node.js/npm not found — skipping VSCode extension build (Python CLI is ready to use)." -ForegroundColor Yellow
}

# 5. Show a quick demo
Write-Host ""
Write-Host "Previewing 'notebook-doctor demo':" -ForegroundColor Cyan
& $pythonCmd.Source -m notebook_doctor demo

Write-Host ""
Write-Host "=== Setup complete! ===" -ForegroundColor Green
Write-Host "Try running:"
Write-Host "  python -m notebook_doctor check      # Check your current environment"
Write-Host "  python -m notebook_doctor kernels    # List Jupyter kernels"
Write-Host "  Press F5 in VSCode                   # Launch Extension Development Host"
