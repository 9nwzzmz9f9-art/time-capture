# Time Capture v1.7.5 — Exclude Non-Worked Time

## Scope
Small, optional enhancement to the routine logging prompt. No changes to fixed scheduling, pending queue, manual Add Time, project/task/note fields, Friday export trigger, or automatic reminders.

## Behavior
- Unchecked by default; choose the number of minutes away inside the displayed scheduled interval.
- Example: 2:00–2:30 with 15 minutes excluded logs 0.25 hours. Two selected projects each receive 0.125 hours.
- Exclusion is not a precise timestamp: the app does not know whether the absence occurred at the start, middle, or end of the capture block. Audit ranges explicitly show the amount excluded and are not merged through that block.
- Use Skip This to exclude a whole block.
- Save & End Day honors the same exclusion.

## Data
- Schema v4 -> v5 adds `excluded_minutes` to `capture_intervals`, default 0 for prior data.
- No activity rows or timestamps are rewritten. Existing activities remain valid.
- `duration_minutes` is the actual credited work. Raw Data gains `Interval Excluded (min)` as its last column.
- When an interval is shared by multiple projects, the audit value repeats on each project row because it applies to the shared interval; it must not be summed across rows.

## Reversal
- Quit the app, then run `rollback_v1_7_5.bat` from the installed app folder.
- Restore the pre-patch source only; do not overwrite the database. A v1.7.4 codebase can read existing activity records, including reduced worked durations.
- After reversal, the v1.7.4 UI/exporter won't show exclusion labels, but time totals remain recorded.

## Validation
- Regression tests cover worked-time allocations, multi-project splits, migration, exports, audit ranges, and invalid exclusion attempts. Qt UI tests run on Windows via the updater.
