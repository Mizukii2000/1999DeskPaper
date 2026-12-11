@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Run setup.bat before launching 1999Desk.
    pause
    exit /b 1
)
set "QTWEBENGINE_CHROMIUM_FLAGS=--enable-unsafe-swiftshader --ignore-gpu-blocklist --use-angle=swiftshader --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows"
start "" /b "%~dp0.venv\Scripts\pythonw.exe" "%~dp0desk.py" %*
