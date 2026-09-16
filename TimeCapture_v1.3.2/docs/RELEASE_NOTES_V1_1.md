# Time Capture v1.1 Beta Release Notes

## Fixed interval capture

Time Capture now maintains its capture clock independently from the reminder window.

- Scheduled boundaries no longer move when a reminder is answered late.
- Every completed interval is saved to SQLite as a pending review item.
- Multiple missed intervals queue in chronological order after meetings, sleep, or a locked computer.
- Save, Skip This, and Review Later do not change the next boundary.
- Pause, Resume, Start Day, End Day, and Exit are the only actions that change the active timeline.
- Pause, End Day, and Exit close the current partial interval and add it to the pending queue.
- Pending intervals survive application restarts.
- The main window and tray tooltip show the number of pending intervals.
- Review Pending opens the oldest unresolved interval.

## Date-range Excel exports

The new Export dialog provides:

- Today
- Previous Day
- Last 5 Days
- Last 30 Days
- This Week
- Previous Week
- This Month
- All History
- Custom Range

Manual filtered exports receive date-based filenames and do not replace the automatic master `TimeCaptureLog.xlsx` export.

## Database migration

The database schema migrates automatically from Version 1 to Version 2. Existing activities and projects are retained. Version 2 adds a durable `capture_intervals` table and an optional interval reference on activity rows.

## Excel repair hotfix included

The v1.1 exporter retains one worksheet AutoFilter and does not create the duplicate table filter that caused Excel repair warnings in the alpha release.
