# Testing

## Automated core suite

Run:

```bat
run_tests.bat
```

The v1.3.2 suite contains 20 tests covering:

- default settings and path resolution;
- activity batches and case-insensitive projects;
- v1 -> v2 database migration;
- pending interval logging and skipping;
- atomic bulk pending skip;
- current-workweek daily and total hours;
- Same as Last project/notes context;
- filtered Excel date ranges and filenames;
- Excel columns and project-hour allocation;
- project workbook add/sync behavior;
- fixed interval catch-up without drift;
- pause partial-interval behavior;
- weekly Monday-Friday range and predictable filename;
- regeneration of the same weekly file without numbered copies.

GitHub Actions also runs the core tests on Windows for supported Python versions.

## Manual Windows smoke tests

### Startup / tray

- Launch normally and confirm a single tray icon.
- Attempt a second launch and confirm single-instance behavior.
- Close the control window and confirm the tray process remains active.
- Exit from the tray and confirm the process ends.

### Capture workflow

- Start a day and verify the next fixed reminder.
- Answer a reminder late and confirm the next reminder does not drift.
- Allow multiple intervals to pass and confirm they queue as pending.
- Save one project and confirm one activity row.
- Save two projects and confirm the interval allocation is split evenly.
- Use Same as Last and confirm both projects and notes are restored.
- Review Later and confirm the interval remains pending.
- Pause and Resume and confirm paused time is excluded.
- Use Save & End Day and confirm the displayed interval is saved before the session ends.
- Create multiple pending intervals and verify Skip Remaining / Skip & End Day behavior.

### Exports

- Confirm `TimeCaptureLog.xlsx` contains full history.
- Test at least one preset filtered export and one custom range.
- Run Export This Week and verify the Monday-Friday filename.
- Regenerate the week and confirm the same file is replaced.
- Point the export folder at a OneDrive-synced folder and confirm local creation/sync.

### Reliability

- Leave an exported workbook open and trigger another export; confirm SQLite data remains safe.
- Leave `ProjectList.xlsx` open and try Add Project; confirm a safe error is displayed.
- Run `diagnose_startup.bat` and confirm startup/log output is readable.

- notification click routing (pending interval vs. main window)
