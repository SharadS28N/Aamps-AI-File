# ==============================================================================
# THE SOFTWARICA COMMAND ROOM — PORTABLE ENVIRONMENT SETUP (Windows PowerShell)
# Softwarica × Superteam Nepal × AWS SBG
# ==============================================================================

[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  ⚡ THE SOFTWARICA COMMAND ROOM: AUTOMATED SETUP (WINDOWS) ⚡" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

# 1. Check Python
Write-Host "[1/4] Checking Python installation..." -ForegroundColor Yellow
$PythonCmd = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $PythonCmd = "py -3"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonCmd = "python"
} else {
    Write-Host "❌ Error: Python 3 could not be found." -ForegroundColor Red
    Write-Host "   Please install Python 3.10+ from python.org or Microsoft Store." -ForegroundColor Red
    Exit 1
}
Write-Host "      Detected Python launcher: $PythonCmd" -ForegroundColor Green

# 2. Virtual Environment
Write-Host "[2/4] Setting up Python virtual environment in $VenvDir..." -ForegroundColor Yellow
if (-not (Test-Path $VenvPython)) {
    if ($PythonCmd -eq "py -3") {
        py -3 -m venv $VenvDir
    } else {
        python -m venv $VenvDir
    }
    Write-Host "      Created new virtual environment." -ForegroundColor Green
} else {
    Write-Host "      Existing virtual environment found." -ForegroundColor Green
}

# 3. Dependencies
Write-Host "[3/4] Installing core dependencies from requirements.txt..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -r (Join-Path $ScriptDir "requirements.txt") --quiet
Write-Host "      Dependencies installed successfully." -ForegroundColor Green

# 4. Generate Double-Click Batch Launchers
Write-Host "[4/4] Creating 1-click desktop/root launchers..." -ForegroundColor Yellow
$LauncherBat = Join-Path $ProjectRoot "launch_command_room.bat"
$BatContent = @"
@echo off
chcp 65001 >nul
title The Softwarica Command Room
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "start_command_room.py" %*
) else (
    python "start_command_room.py" %*
)
pause
"@
Set-Content -Path $LauncherBat -Value $BatContent -Encoding ASCII

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  ✅ SETUP COMPLETE! READY FOR SOFTWARICA COMMAND ROOM SHOWCASE" -ForegroundColor Green
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  To launch the presentation and dual-projector HUD, simply run:" -ForegroundColor White
Write-Host "      .\launch_command_room.bat" -ForegroundColor Yellow
Write-Host "  Or in PowerShell:" -ForegroundColor White
Write-Host "      & .\.venv\Scripts\python.exe start_command_room.py" -ForegroundColor Yellow
Write-Host "======================================================================" -ForegroundColor Cyan
