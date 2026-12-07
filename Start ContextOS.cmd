@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    where py >nul 2>nul
    if errorlevel 1 (
        echo ContextOS requires Python 3.11 or newer.
        pause
        exit /b 1
    )
    py -3 -B contextos.py --open
) else (
    python -B contextos.py --open
)
if errorlevel 1 pause
