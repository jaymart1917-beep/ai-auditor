@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m auditor.download
echo.
pause
