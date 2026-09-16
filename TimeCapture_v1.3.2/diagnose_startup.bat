@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Time Capture is not set up yet.
    echo Run setup_windows.bat first.
    pause
    exit /b 1
)
set "PYTHONPATH=%CD%\src"
".venv\Scripts\python.exe" -m timecapture

echo.
echo Time Capture exited. Review any error above and the Logs folder.
pause
