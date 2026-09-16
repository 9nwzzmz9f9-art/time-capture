@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Time Capture is not set up yet.
    echo Run setup_windows.bat first.
    pause
    exit /b 1
)
set "PYTHONPATH=%CD%\src"
start "" ".venv\Scripts\pythonw.exe" -m timecapture --minimized
