@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo AI Auditor needs its .venv folder, and it is missing.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m app
