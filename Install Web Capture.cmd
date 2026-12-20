@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    py -3 -m pip install --upgrade --target .capture --only-binary=:all: "playwright==1.66.1"
) else (
    python -m pip install --upgrade --target .capture --only-binary=:all: "playwright==1.66.1"
)
if errorlevel 1 (
    echo Installation failed. Check Python, pip and your connection.
    pause
    exit /b 1
)
echo Web capture is installed. Use Chrome or Edge on this computer.
pause
