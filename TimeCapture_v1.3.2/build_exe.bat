@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup_windows.bat first.
    pause
    exit /b 1
)
call ".venv\Scripts\activate.bat"
python -m pip install -r requirements-dev.txt
if errorlevel 1 goto :error
python -m PyInstaller --noconfirm --clean TimeCapture.spec
if errorlevel 1 goto :error
copy /y "README.md" "dist\TimeCapture\README.md" >nul

rem Runtime folders and files are created by the application on first launch.
rem Do not package a developer's ProjectList, database, settings, exports, or logs.

echo.
echo Build complete: dist\TimeCapture\TimeCapture.exe
echo Runtime data will be created beside the executable on first launch.
pause
exit /b 0

:error
echo.
echo Build failed. Review the messages above.
pause
exit /b 1
