# Time Capture v1.9.1 — Round-number capture prompts

## Scope

Behaviour change to the capture schedule. The first prompt after starting the
day or resuming from a pause now lands on the next round boundary for the
configured interval instead of one full interval after whenever the clock was
started. No database migration.

## What changed

- Prompts are anchored to round clock times: with a 15-minute interval they
  come at :00/:15/:30/:45; with 30 minutes at :00/:30. Starting at 9:07 with a
  30-minute interval means the first prompt is 9:30, covering 9:07–9:30.
- Resuming from a pause snaps the same way, so prompts return to round times
  after every break.
- Starting the clock less than a minute before a boundary rolls the first
  prompt to the following boundary; the few seconds fold into that block and
  nothing is lost.
- Crash recovery caps the restored block at the same grid boundary, so an
  outage can no longer overstate captured time.
- Intervals that do not divide 60 (for example 25 minutes) still snap to the
  top-of-hour grid but cycle through non-round minutes afterwards.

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

## Data

- Unchanged schema (v5). A v1.9.0 database opens directly.
- Data lives beside the source and is gitignored: `Database/`, `Config/`,
  `Exports/`, `Logs/`, `Backups/`, `ProjectList.xlsx`. Updates never touch it.

## Licence

MIT (`LICENSE`). Third-party components and their licences are listed in
`THIRD-PARTY.md`.

## Rollback

Check out the previous tag (`git checkout v1.9.0`), or keep a copy of the old
folder. The data is compatible in both directions.
