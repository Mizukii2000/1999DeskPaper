@echo off
setlocal
cd /d "%~dp0"
set "VENV_PYTHON=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%VENV_PYTHON%" goto missing
"%VENV_PYTHON%" "%~dp0uninstall.py"
exit /b %errorlevel%

:missing
powershell.exe -NoProfile -WindowStyle Hidden -Command "Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show('找不到 Python 运行环境（.venv）。' + [Environment]::NewLine + [Environment]::NewLine + '如需卸载，直接删除整个文件夹即可。', '1999Desk uninstall', 'OK', 'Information')"
exit /b 1
