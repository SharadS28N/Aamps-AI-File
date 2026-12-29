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
