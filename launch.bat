@echo off
setlocal
cd /d "%~dp0"

rem ---- Clear the "downloaded from the internet" mark once ----
rem Windows stamps every file in a downloaded zip with Zone.Identifier and
rem warns before running launch.bat. Unblocking here means the user only has to
rem accept that warning a single time; a marker file makes it a one-off.
if not exist "%~dp0.unblocked" call :unblock

set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"

rem ---- Fast path: an existing env with QtWebEngine can launch right away ----
if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" -c "from PySide6.QtWebEngineWidgets import QWebEngineView" >nul 2>&1
    if not errorlevel 1 goto launch
)

rem ---- First run, or the environment is incomplete: set it up ----
echo First launch, preparing the environment...
echo.

if not exist ".venv\Scripts\python.exe" (
    call :find_python
    if errorlevel 1 goto missing_python
)
call :install_dependencies
if errorlevel 1 goto failed

:launch
set "QTWEBENGINE_CHROMIUM_FLAGS=--enable-unsafe-swiftshader --ignore-gpu-blocklist --use-angle=swiftshader --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows"
start "" /b "%~dp0.venv\Scripts\pythonw.exe" -B "%~dp0desk.py" %*
exit /b 0

:install_dependencies
".venv\Scripts\python.exe" -m pip install -r requirements.txt
exit /b %errorlevel%

:missing_python
where.exe winget >nul 2>&1
if errorlevel 1 goto manual_python
choice /C YN /N /M "Python 3.13 (64-bit) is required. Install it now using Windows Package Manager? [Y/N] "
if errorlevel 2 goto manual_python
winget install --id Python.Python.3.13 --exact --source winget --scope user --architecture x64 --accept-source-agreements
if errorlevel 1 goto manual_python
call :find_python
if errorlevel 1 goto manual_python
call :install_dependencies
if errorlevel 1 goto failed
goto launch

:find_python
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" (
    call :create_venv "%LocalAppData%\Programs\Python\Python313\python.exe"
    if not errorlevel 1 exit /b 0
)
py -3.13 -c "import struct; raise SystemExit(struct.calcsize('P') != 8)" >nul 2>&1
if not errorlevel 1 (
    py -3.13 -m venv ".venv"
    if not errorlevel 1 exit /b 0
)
call :create_venv python
exit /b %errorlevel%

:create_venv
"%~1" -c "import sys,struct; raise SystemExit(sys.version_info[:2] != (3,13) or struct.calcsize('P') != 8)" >nul 2>&1
if errorlevel 1 exit /b 1
"%~1" -m venv ".venv"
exit /b %errorlevel%

:manual_python
echo.
echo Install 64-bit Python 3.13 from https://www.python.org/downloads/windows/ and run launch.bat again.
pause
exit /b 1

:failed
echo.
echo Setup failed. Check that Python is on PATH and PyPI is reachable.
pause
exit /b 1

:unblock
rem Strip Zone.Identifier from our own files so Windows stops warning.
rem .venv is skipped: pip output is large and never executed directly.
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$r='%~dp0'; Get-ChildItem -LiteralPath $r -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\\.venv\\' -and $_.FullName -notmatch '\\__pycache__\\' -and $_.Name -ne '.unblocked' } | ForEach-Object { if (Get-Item -LiteralPath $_.FullName -Stream Zone.Identifier -ErrorAction SilentlyContinue) { Unblock-File -LiteralPath $_.FullName -ErrorAction SilentlyContinue } }" >nul 2>&1
>>"%~dp0.unblocked" echo done
exit /b 0
