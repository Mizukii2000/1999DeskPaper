@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv ".venv" || goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
echo Setup complete. Run launch.bat to start 1999Desk.
pause
exit /b 0
:failed
echo Setup failed. Check that Python is on PATH and PyPI is reachable.
pause
exit /b 1
