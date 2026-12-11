@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   1999Desk - Unblock Files
echo ============================================
echo.
echo Removing the "downloaded from the internet" mark
echo so launch.bat no longer triggers a security warning.
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root='%~dp0'; $n=0; Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\\\.venv\\\\' -and $_.FullName -notmatch '\\\\__pycache__\\\\' } | ForEach-Object { if (Get-Item -LiteralPath $_.FullName -Stream Zone.Identifier -ErrorAction SilentlyContinue) { Unblock-File -LiteralPath $_.FullName -ErrorAction SilentlyContinue; $n++ } }; Write-Host ''; Write-Host ('Unblocked ' + $n + ' file(s).')"

echo.
echo Done. You can now run launch.bat normally.
echo.
pause
