# Time Capture v1.9.0 — Install and update from GitHub

## Scope

Distribution change. The application's behaviour is unchanged from v1.8.0; how
it is installed and updated is entirely different. No database migration.

## Install (colleagues, one time)

1. Install **Python 3.12+** (tick "Add python.exe to PATH") and **Git for Windows**.
2. `git clone https://github.com/9nwzzmz9f9-art/time-capture.git C:\TC\TimeCapture`
3. Double-click `setup_windows.bat` in that folder.

Setup verifies the Python version, warns if the folder is under OneDrive or the
path exceeds 60 characters (PySide6 fails there), creates the virtual
environment, installs dependencies, and adds Desktop and Start Menu shortcuts.

Use a short path such as `C:\TC\TimeCapture`. Do not install under OneDrive.

## Update

1. Exit Time Capture from the tray icon.
2. Double-click `update_timecapture.bat`.
3. Start the app (the script offers to do this).

The script refuses to run while the app is open or if the folder is not a git
checkout, runs `git pull --ff-only`, and reinstalls dependencies only when
`requirements.txt` changed. Nothing is changed if the pull fails.

## Update notice

When a newer tagged release exists, the app shows a one-line banner and a tray
notification. The check runs at most once per 24 hours, never blocks startup,
and fails silently when offline. Settings → **Check for updates** disables it.
Dismissing a version stops that version's notice permanently.

Releases must therefore be tagged; an untagged release is invisible to users.

## Data

- Unchanged schema (v5). A v1.8.0 database opens directly.
- Data lives beside the source and is gitignored: `Database/`, `Config/`,
  `Exports/`, `Logs/`, `Backups/`, `ProjectList.xlsx`. Updates never touch it.
- Moving from a v1.8.0 folder: copy those items into the new clone. Nothing is
  converted.

## Licence

MIT (`LICENSE`). Third-party components and their licences are listed in
`THIRD-PARTY.md`.

## Rollback

Check out the previous tag (`git checkout v1.8.0`), or keep a copy of the old
folder. The data is compatible in both directions.
