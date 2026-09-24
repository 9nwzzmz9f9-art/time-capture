# Time Capture v1.5.0 Release Notes

## Manual Add Time / Backfill

v1.5 adds a focused backfill workflow for work that was missed because Time Capture was paused, not resumed, or otherwise not running.

Use **Add Time** from the main window or tray menu. Enter a date, start time, end time, one or more projects, and a separate optional note for each selected project. Multi-project entries divide the entered duration evenly, matching normal captured intervals.

Manual entries are written to the same `activities` ledger as automatic capture and therefore participate in:

- current-week daily and total hours;
- deterministic Date -> Project -> Note consolidation;
- Weekly Summary;
- master, filtered, and weekly Excel exports;
- project/note audit ranges.

The fixed capture schedule is never altered by manual entry.

## Overlap protection

Before saving, Time Capture checks the proposed manual period against:

- already logged activity; and
- pending capture intervals.

If overlap is found, the app shows the affected ranges and requires an explicit **Add Anyway** decision. Skipped intervals are not treated as occupied time.

## Source traceability and migration

SQLite schema version 3 adds `activities.source` with values `automatic` or `manual`. Existing rows migrate automatically to `automatic`. Historical records are preserved unchanged otherwise.

The normal raw Excel export remains backward-compatible with the existing six columns; `source` is internal traceability and is not added as a prominent timesheet field.
