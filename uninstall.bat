@echo off
setlocal
cd /d "%~dp0"
set "VENV_PYTHON=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%VENV_PYTHON%" goto missing
"%VENV_PYTHON%" "%~dp0uninstall.py"
exit /b %errorlevel%

:missing
powershell.exe -NoProfile -WindowStyle Hidden -Command "Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show('Python environment (.venv) not found.' + [Environment]::NewLine + [Environment]::NewLine + 'To uninstall, delete the whole folder.', '1999DeskPaper uninstall', 'OK', 'Information')"
exit /b 1
