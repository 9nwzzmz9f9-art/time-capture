# Deployment

Time Capture is distributed as source from GitHub. Each colleague clones the
repository, runs `setup_windows.bat` once, and updates with `update_timecapture.bat`.

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| [Python](https://www.python.org/downloads/windows/) | 3.12 or newer | Tick **Add python.exe to PATH**, or rely on the `py` launcher. Setup refuses older versions. |
| [Git for Windows](https://git-scm.com/download/win) | Any current | Needed to clone and for `update_timecapture.bat`. |

## Install

1. `git clone https://github.com/9nwzzmz9f9-art/time-capture.git C:\TC\TimeCapture`
2. Double-click `setup_windows.bat`. It creates `.venv`, installs `requirements.txt`, and adds Desktop and Start Menu shortcuts to `run_timecapture.bat`.
3. Use `diagnose_startup.bat` when troubleshooting.

> **Use a short local path, not OneDrive.** PySide6 contains deeply nested files that exceed Windows path limits under long or OneDrive-synced folders, and OneDrive syncing a live SQLite database risks corruption. `setup_windows.bat` warns when the folder is under OneDrive or longer than 60 characters. `C:\TC\TimeCapture` is recommended.

## Update

Exit Time Capture from the tray, then double-click `update_timecapture.bat`. It runs `git pull --ff-only`, reinstalls dependencies only when `requirements.txt` changed, and shows the old and new version. It refuses to run while Time Capture is running (Windows locks files in `.venv` that are in use) and stops without changing anything if the checkout has local edits or has diverged.

Once a day the app asks GitHub for the highest version tag and, when it is newer than the running version, shows a tray notification and a one-line banner. Turn this off in Settings → **Check for updates**. The request carries no time data.

## Where data lives

All user data sits beside the source and is gitignored, so `git pull` never touches it:

- `Database/` — SQLite activity history
- `Config/settings.json`
- `ProjectList.xlsx`
- `Exports/`, `Logs/`, `Backups/`

To move a machine, copy those alongside a fresh clone. Nothing is uploaded anywhere.

## Start with Windows

When enabled in Settings, the app registers itself for the current user under the Windows `Run` registry key. Administrator rights are not required.

## Portable build

`build_exe.bat` can still produce a local PyInstaller folder build, but it is not how Time Capture is distributed and the update notice and `update_timecapture.bat` assume a git checkout.
