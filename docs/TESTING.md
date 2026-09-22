# Testing

## Automated core suite

Run:

```bat
run_tests.bat
```

The v1.4.0 suite contains 29 tests covering:

- default settings and path resolution;
- activity batches and case-insensitive projects;
- v1 -> v2 database migration;
- pending interval logging and skipping;
- atomic bulk pending skip;
- current-workweek daily and total hours;
- legacy Same as Last database context;
- per-project note storage and effective latest context;
- strict blank-note continuation across adjacent intervals;
- independent continuation for multiple projects;
- continuation breaks caused by skipped intervals and time gaps;
- deterministic Date -> Project -> Note consolidation;
- contiguous range merging and noncontiguous audit ranges;
- conservative handling of legacy rows without `interval_id`;
- filtered Excel date ranges and filenames;
- raw Excel columns and project-hour allocation;
- Daily Summary and Detailed Summary Excel sheets;
- preservation of raw blank notes in exports;
- project workbook add/sync behavior;
- fixed interval catch-up without drift;
- pause partial-interval behavior;
- weekly Monday-Friday range and predictable filename;
- regeneration of the same weekly file without numbered copies;
- notification click routing.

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
- Save one project and confirm one activity row and one compact note field.
- Select two projects and confirm each project receives its own note field and the interval allocation is split evenly.
- Enter different notes for two selected projects and confirm the raw export preserves the correct note on each project row.
- Leave a note blank after the same project in the immediately preceding interval and confirm the summary inherits the prior effective note.
- Insert a skipped interval or project switch, then leave the original project's next note blank and confirm the summary shows `(No note)` rather than searching backward.
- Use Same as Last and confirm projects plus per-project effective notes are restored.
- Review Later and confirm the interval remains pending.
- Pause and Resume and confirm paused time is excluded.
- Use Save & End Day and confirm the displayed interval is saved before the session ends.
- Create multiple pending intervals and verify Skip Remaining / Skip & End Day behavior.
- Click a Windows reminder notification and confirm the logging popup is foregrounded.

### Summary views

- Open Weekly Summary and compare project/note totals against raw rows.
- Confirm directly contiguous matching entries show one merged time range.
- Confirm the same project/note later in the day contributes to the same total but keeps a separate range.
- Test Copy Current View on both tabs.

### Exports

- Confirm `TimeCaptureLog.xlsx` contains full raw history only.
- Test at least one preset filtered export and one custom range; confirm all three sheets are present.
- Run Export This Week and verify the Monday-Friday filename and all three sheets.
- Regenerate the week and confirm the same file is replaced.
- Point the export folder at a OneDrive-synced folder and confirm local creation/sync.

### Reliability

- Leave an exported workbook open and trigger another export; confirm SQLite data remains safe.
- Leave `ProjectList.xlsx` open and try Add Project; confirm a safe error is displayed.
- Run `diagnose_startup.bat` and confirm startup/log output is readable.
