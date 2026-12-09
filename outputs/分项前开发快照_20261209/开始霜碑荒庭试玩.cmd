@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Playtest.ps1" -Solo -GameCamera -FrostCourt
if not errorlevel 1 exit /b 0
pause
exit /b 1
