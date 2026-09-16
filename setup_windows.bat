@echo off
setlocal
cd /d "%~dp0"

echo Setting up Time Capture...
echo.
echo NOTE: If PySide6 fails with a Windows long-path error, move this repository
echo to a short local path such as C:\TC\TimeCapture and run setup again.
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    py -3.14 -m venv .venv
    if errorlevel 1 py -3 -m venv .venv
) else (
    python -m venv .venv
)
if errorlevel 1 goto :error

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto :error
python -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo.
echo Setup complete.
echo Double-click run_timecapture.bat to start the application.
pause
exit /b 0

:error
echo.
echo Setup failed. Review the messages above.
pause
exit /b 1
