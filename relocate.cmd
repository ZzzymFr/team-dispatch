@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run this in the original installed Team Dispatch V5 folder.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -I "%~dp0relocate.py"
set "rc=%errorlevel%"
pause
exit /b %rc%
