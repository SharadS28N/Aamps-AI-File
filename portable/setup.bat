@echo off
chcp 65001 >nul
title The Softwarica Command Room - Windows Setup
cd /d "%~dp0"

echo ======================================================================
echo   ⚡ THE SOFTWARICA COMMAND ROOM: AUTOMATED SETUP (WINDOWS) ⚡
echo ======================================================================

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"

pause
