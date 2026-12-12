<#
.SYNOPSIS
    One-command setup for KernelDoc (Windows PowerShell).
.DESCRIPTION
    Checks Python, installs the `kerneldoc` CLI, runs tests, builds the VSCode
    extension (if Node.js is installed), and runs a quick demo.
#>

$ErrorActionPreference = "Continue"
$Root = $PSScriptRoot

Write-Host "=== KernelDoc Setup ===" -ForegroundColor Cyan

# 1. Find Python
$pythonExe = $null
foreach ($cmdName in @("python", "py")) {
    $cmd = Get-Command $cmdName -ErrorAction SilentlyContinue
    if ($cmd) {
        $pythonExe = $cmd.Source
        break
    }
}

if (-not $pythonExe) {
    Write-Host "[ERROR] Python 3.8+ was not found on PATH." -ForegroundColor Red
    Write-Host "Download Python from https://www.python.org/downloads/ (check 'Add Python to PATH') and re-run .\setup.ps1"
    exit 1
}

$pyVersion = & $pythonExe --version
Write-Host "[OK] Found $pyVersion" -ForegroundColor Green

# 2. Install kerneldoc CLI (zero third-party runtime dependencies)
Write-Host ""
Write-Host "Installing kerneldoc CLI..." -ForegroundColor Cyan
$installedCli = $false
& $pythonExe -m pip install --no-build-isolation -e $Root 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
    $installedCli = $true
} else {
    & $pythonExe -m pip install -e $Root
    if ($LASTEXITCODE -eq 0) {
        $installedCli = $true
    }
}

if ($installedCli) {
    Write-Host "[OK] Installed! You can run 'kerneldoc check' anywhere." -ForegroundColor Green
} else {
    Write-Host "[INFO] Could not install globally via pip; you can still run directly with:" -ForegroundColor Yellow
    Write-Host "       `$env:PYTHONPATH=`"src`"; python -m kerneldoc check"
}

# 3. Run Python tests
Write-Host ""
Write-Host "Running Python tests..." -ForegroundColor Cyan
$env:PYTHONPATH = Join-Path $Root "src"
& $pythonExe -m unittest discover -s (Join-Path $Root "tests") -v
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Python tests failed." -ForegroundColor Red
    exit 1
}

# 4. Build VSCode extension if Node.js is installed
Write-Host ""
$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if ($npmCmd) {
    Write-Host "Building VSCode extension..." -ForegroundColor Cyan
    npm --prefix (Join-Path $Root "vscode-extension") install
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    npm --prefix (Join-Path $Root "vscode-extension") test
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "[OK] VSCode extension built! Open this folder in VSCode and press F5 to try it." -ForegroundColor Green
} else {
    Write-Host "[INFO] Node.js not found — skipped VSCode extension build (Python CLI is ready)." -ForegroundColor Yellow
}

# 5. Preview demo
Write-Host ""
Write-Host "Previewing 'kerneldoc demo':" -ForegroundColor Cyan
& $pythonExe -m kerneldoc demo

Write-Host ""
Write-Host "=== Ready to go! ===" -ForegroundColor Green
Write-Host "Next commands:"
Write-Host "  kerneldoc check        # Check your current Python & Jupyter kernel"
Write-Host "  kerneldoc kernels      # List all Jupyter kernels on your machine"
Write-Host "  Press F5 in VSCode     # Launch the KernelDoc extension"
