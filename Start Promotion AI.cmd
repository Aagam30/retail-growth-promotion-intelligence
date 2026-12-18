@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" start_local_ai.py
) else (
    python start_local_ai.py
)
pause
