@echo off
setlocal
cd /d "%~dp0"
where pythonw >nul 2>&1
if %errorlevel%==0 (
  start "" pythonw -B "%~dp0tray.py"
) else (
  start "" python -B "%~dp0tray.py"
)
