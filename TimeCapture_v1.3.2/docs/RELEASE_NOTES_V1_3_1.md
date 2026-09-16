# Time Capture v1.3.1 - Bulk Pending Skip

## Purpose

Version 1.3.1 is a small quality-of-life release for the common case where Time Capture is left running after the user walks away late in the day and a large backlog of pending intervals accumulates.

## Skip Remaining

When more than one interval is waiting for review, the reminder window displays **Skip Remaining...** in addition to **Skip This**.

Selecting **Skip Remaining...** opens a confirmation that shows:

- the number of pending intervals;
- the start and end of the pending time range; and
- a reminder that previously logged activity is not changed.

The confirmation provides two actions:

### Skip Remaining

Marks every currently pending capture interval as skipped in one database transaction. Time Capture remains in its current running/paused state.

### Skip & End Day

Designed for the forgotten-end-of-day case. Time Capture:

1. captures any full interval that became due before the confirmation was completed;
2. marks all pending intervals as skipped;
3. discards only the current unfinished partial interval;
4. stops reminders; and
5. returns to **Idle**.

This prevents a new partial interval from being added to the pending queue immediately after the bulk cleanup.

## Safety

- Bulk skip updates only capture intervals whose status is `pending`.
- Existing `logged` intervals and their activity records are not modified.
- No SQLite schema migration is required.
- Existing weekly export behavior is unchanged.
