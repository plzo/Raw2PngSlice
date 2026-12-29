@echo off
powershell.exe -NoProfile -File "%~dp0build\one-click.ps1" -Kind installer
if errorlevel 1 (pause & exit /b 1)
pause
