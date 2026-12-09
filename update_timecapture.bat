@echo off
setlocal
cd /d "%~dp0"
title Update Time Capture

echo Updating Time Capture in %CD%
echo.

rem Windows locks files that a running program has open, including pythonw.exe
rem and the PySide6 DLLs inside .venv, so an update while the app runs can fail
rem halfway. tasklist cannot tell which folder a pythonw.exe came from, so any
rem running pythonw.exe is treated as possibly Time Capture.
tasklist /NH /FI "IMAGENAME eq TimeCapture.exe" 2>nul | find /I "TimeCapture.exe" >nul
if not errorlevel 1 goto :running
tasklist /NH /FI "IMAGENAME eq pythonw.exe" 2>nul | find /I "pythonw.exe" >nul
if not errorlevel 1 goto :running

if not exist ".git" (
    echo This folder is not a git checkout; download the repository again from GitHub.
    goto :fail
)

where git >nul 2>nul
if errorlevel 1 (
    echo Git was not found. Install Git for Windows from https://git-scm.com/download/win
    goto :fail
)

call :read_version OLD_VERSION
set "OLD_HEAD="
for /f %%H in ('git rev-parse HEAD') do set "OLD_HEAD=%%H"

echo Fetching the latest version...
git pull --ff-only
if errorlevel 1 (
    echo.
    echo The update was not applied and nothing was changed.
    echo Usually this means files in this folder were edited locally, or this copy
    echo has diverged from GitHub or is not on the main branch.
    echo Run "git status" in this folder to see why. Your data is not affected.
    goto :fail
)

set "NEW_HEAD="
for /f %%H in ('git rev-parse HEAD') do set "NEW_HEAD=%%H"

rem Compare against the commit recorded before the pull rather than HEAD@{1}:
rem that reflog entry is an older update when this pull changed nothing, and
rem may not exist at all in a fresh clone.
set "REQS_CHANGED="
if not "%OLD_HEAD%"=="%NEW_HEAD%" (
    for /f %%F in ('git diff --name-only %OLD_HEAD% HEAD -- requirements.txt') do set "REQS_CHANGED=1"
)

echo.
if defined REQS_CHANGED (
    if not exist ".venv\Scripts\python.exe" (
        echo requirements.txt changed but .venv is missing. Run setup_windows.bat.
        goto :fail
    )
    echo requirements.txt changed; installing dependencies...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Installing dependencies failed. Run setup_windows.bat, then start Time Capture.
        goto :fail
    )
) else (
    echo requirements.txt unchanged; skipping dependency install.
)

call :read_version NEW_VERSION
echo.
if "%OLD_HEAD%"=="%NEW_HEAD%" (
    echo Already up to date. Version %NEW_VERSION%.
) else if "%OLD_VERSION%"=="%NEW_VERSION%" (
    echo Updated to the latest code. Version is still %NEW_VERSION%.
) else (
    echo Updated: %OLD_VERSION% -^> %NEW_VERSION%
)

echo.
set "ANSWER="
set /p "ANSWER=Start Time Capture now? [Y/n] "
if /I "%ANSWER%"=="n" goto :done
if /I "%ANSWER%"=="no" goto :done
call "%~dp0run_timecapture.bat"

:done
echo.
pause
exit /b 0

:running
echo Time Capture may be running: TimeCapture.exe or pythonw.exe is open.
echo pythonw.exe could also be another Python program.
echo Exit Time Capture from its tray icon - right-click, Exit - then run this again.
goto :fail

:fail
echo.
pause
exit /b 1

:read_version
rem Reads __version__ = "X.Y.Z" from the source into the variable named by %1.
set "TC_RAW=unknown"
for /f "tokens=2 delims==" %%V in ('findstr /B /C:"__version__" "src\timecapture\__init__.py" 2^>nul') do set "TC_RAW=%%V"
set "TC_RAW=%TC_RAW: =%"
set "TC_RAW=%TC_RAW:"=%"
set "%~1=%TC_RAW%"
exit /b 0
