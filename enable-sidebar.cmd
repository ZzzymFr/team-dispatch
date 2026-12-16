@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist "settings.json" goto fresh
if not exist ".venv\Scripts\python.exe" goto fresh
".venv\Scripts\python.exe" -X utf8 -I "install.py" --enable-sidebar
set "rc=%errorlevel%"
pause
exit /b %rc%
:fresh
call "%~dp0install.cmd"
exit /b %errorlevel%
