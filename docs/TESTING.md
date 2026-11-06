# Testing

## Automated core suite

Run:

```bat
run_tests.bat
```

The v1.7.2 suite defines **59 tests** covering the existing capture/export workflow, manual backfill, project/task-specific same-day note history, project task dropdowns, editable note dropdowns, the simplified consolidated export, the v1.6 UI redesign, and incremental project-selection behavior. Qt UI tests skip automatically only when PySide6 is unavailable. Manual-entry coverage includes:

- creating a simple manual entry;
- multi-project manual entries with independent notes and equal allocation;
- manual time in current-week daily and weekly totals;
- manual rows in raw and summary Excel exports;
- detection of overlaps with logged activity and pending intervals;
- proof that manual inserts do not shift the fixed timeline;
- consolidation of manual and automatic time into a single contiguous range;
- blank-note continuation from an immediately preceding manual entry;
- v2 -> v3 schema migration with existing data preserved and marked `automatic`;
- v3 -> v4 task-column migration with historical task values left blank;
- project-specific task workbook loading and duplicate removal;
- task-aware blank-note continuation, manual backfill, consolidation, and export.

The regression suite also covers configuration, project synchronization, pending intervals, bulk skip, fixed-boundary catch-up, pause behavior, strict blank-note continuation, deterministic summaries, filtered exports, weekly automation exports, and notification-click routing.

GitHub Actions runs the core tests on Windows for supported Python versions.

## Manual Windows smoke tests

### Add Time

- Open **Add Time** from the main window and tray menu.
- Confirm Date, Start, End, project selection, and per-project notes are available.
- Add one hour to one project and confirm the main-window week total updates immediately.
- Add one hour split across two projects and confirm each receives 0.5 hour and its own note.
- While the capture clock is running, add historical time and confirm the displayed next reminder does not move.
- Add time that overlaps a logged interval and confirm the overlap warning defaults to Cancel.
- Add time that overlaps a pending interval and confirm the warning lists the pending range.
- Choose **Add Anyway** only for a deliberate test and confirm the entry is saved.
- Backfill time directly before an automatic interval and confirm Weekly Summary consolidates matching project/note work normally.


### Project tasks

- Confirm an existing `ProjectList.xlsx` receives a blank **Tasks** worksheet on startup when the workbook is writable.
- Add Project/Task rows, restart Time Capture, and confirm only projects with configured tasks show a Task dropdown.
- Confirm Save remains disabled for a tasked project until a task is selected.
- Confirm taskless projects retain the original Project -> Note workflow.
- Confirm Same as Last restores Project + Task + Note.
- Confirm note history changes when switching between tasks under the same project.
- Confirm Add Time uses the same optional Task dropdown behavior.

### Existing capture workflow

- Start a day and verify the next fixed reminder.
- Answer a reminder late and confirm the next reminder does not drift.
- Allow multiple intervals to pass and confirm they queue as pending.
- Verify per-project notes, Same as Last, Review Later, Pause/Resume, Save & End Day, Skip Remaining, and notification-click behavior.
- Verify the main-window **End Day** button is enabled while Active/Paused, disabled while Idle, and queues an active partial interval for Pending Review.

### Exports and summaries

- Confirm the note input for each selected project is editable and offers only that project's unique same-day notes.
- Confirm a newly typed note and a blank note can still be saved.
- Confirm `TimeCaptureLog.xlsx` contains the Raw Data sheet with Date, Start, End, Project, Task, Hours, Notes, and Source.
- Confirm manual entries appear in Raw Data with `Source = manual`.
- Confirm filtered and weekly exports contain only Consolidated Summary and Raw Data.
- Confirm Consolidated Summary uses the column order Project, Task, Hours, Note, Time Ranges; shows prominent daily totals; uses shaded project total headers; shows named task subtotal rows; and preserves consolidated note rows plus merged/non-contiguous time ranges.
- Compare consolidated totals/ranges against manual + automatic raw rows.
