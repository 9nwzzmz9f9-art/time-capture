@echo off
setlocal
cd /d "%~dp0"

echo Setting up Time Capture in %CD%
echo.

rem --- Short, local path ------------------------------------------------------
rem PySide6 installs deeply nested files that exceed the Windows path limit
rem under long folders, and OneDrive sync interferes with the venv and database.
set "HERE=%CD%"
set "PATH_WARNING="
rem Substring replacement is case-insensitive, so this matches any "OneDrive".
if not "%HERE:onedrive=%"=="%HERE%" set "PATH_WARNING=1"
set "HERE_TAIL=%HERE:~60%"
if defined HERE_TAIL set "PATH_WARNING=1"
if not defined PATH_WARNING goto :path_ok
echo ************************************************************************
echo  WARNING: this folder is under OneDrive or its path is over 60 characters:
echo    %HERE%
echo  PySide6 breaks under long or OneDrive paths. Setup or startup may fail.
echo  Recommended: clone to C:\TC\TimeCapture and run setup there instead.
echo ************************************************************************
set "ANSWER="
set /p "ANSWER=Continue here anyway? [y/N] "
if /I "%ANSWER%"=="y" goto :path_ok
if /I "%ANSWER%"=="yes" goto :path_ok
echo Setup cancelled. Nothing was installed.
pause
exit /b 1
:path_ok

rem --- Python 3.12 or newer ---------------------------------------------------
set PY_CHECK=-c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
set "PY="
where py >nul 2>nul
if errorlevel 1 goto :try_python
py -3.14 %PY_CHECK% >nul 2>nul && set "PY=py -3.14"
if not defined PY py -3 %PY_CHECK% >nul 2>nul && set "PY=py -3"
:try_python
if not defined PY python %PY_CHECK% >nul 2>nul && set "PY=python"
if defined PY goto :python_ok
echo Python 3.12 or newer was not found.
echo Install it from https://www.python.org/downloads/windows/
echo and tick "Add python.exe to PATH" in the installer, then run this again.
goto :error
:python_ok
%PY% -c "import sys; print('Using Python', sys.version.split()[0])"

%PY% -m venv .venv
if errorlevel 1 goto :error

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto :error
python -m pip install -r requirements.txt
if errorlevel 1 goto :error

rem --- Shortcuts --------------------------------------------------------------
rem Paths go through environment variables so spaces and quotes need no escaping.
echo.
echo Creating Desktop and Start Menu shortcuts...
set "TC_TARGET=%CD%\run_timecapture.bat"
set "TC_HOME=%CD%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference = 'Stop'; try { $shell = New-Object -ComObject WScript.Shell; foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { $link = $shell.CreateShortcut((Join-Path $dir 'Time Capture.lnk')); $link.TargetPath = $env:TC_TARGET; $link.WorkingDirectory = $env:TC_HOME; $link.WindowStyle = 7; $link.Description = 'Time Capture'; $link.Save() } } catch { Write-Host $_; exit 1 }"
if errorlevel 1 (
    echo WARNING: shortcuts could not be created. Start Time Capture with run_timecapture.bat instead.
)

echo.
echo Setup complete.
echo   Start:  double-click the "Time Capture" shortcut, or run_timecapture.bat
echo   Update: double-click update_timecapture.bat
echo   Data:   stays in this folder and is never uploaded.
pause
exit /b 0

:error
echo.
echo Setup failed. Review the messages above.
pause
exit /b 1
