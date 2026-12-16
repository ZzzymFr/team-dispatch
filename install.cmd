@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
where py.exe >nul 2>&1
if errorlevel 1 (
    python -X utf8 -I "%~dp0install.py" --wizard
) else (
    py -3 -X utf8 -I "%~dp0install.py" --wizard
)
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Setup failed. Check Python 3.11+ and the messages above.
pause
exit /b %rc%
