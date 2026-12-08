# Time Capture v1.8.0 — Correct and navigate logged time

## Scope

Reliability and usability pass. No changes to the fixed interval schedule, the
project/task/note workflow, the reminder cadence, or the export formats beyond
the week boundary described below.

## Behavior

- **The work week is Saturday–Friday.** Week totals, the seven day tiles, and the
  weekly export all use it. The weekly file is named
  `TimeCapture_Week_<saturday>_to_<friday>.xlsx`.
- Automatic weekly export fires when a Friday **Save & End Day** closes the
  week; ending the day on Saturday or Sunday catches up on the week just finished.
- **Edit Entries** (tray menu and main window) corrects the project, task and
  notes of a logged entry. Times are not editable — delete and re-enter instead,
  so an interval's minutes always add up to its worked time.
- Deleting an entry that came from a capture interval removes that interval's
  rows and returns the interval to pending, so it can be answered again.
- **Computer was asleep**: a 60 s heartbeat; a gap of 180 s or more while running
  offers to skip the pending intervals entirely inside the sleep window. Nothing
  is skipped without confirmation, and an interval that straddles wake-up is
  never offered.
- The reminder can now move through the pending queue (‹ 2 of 5 ›) instead of
  strict oldest-first. Whatever was typed per interval is kept as a draft until
  that interval is saved or skipped.
- Add Time sizes itself to the available screen (fits 1366×768 at 125 % scaling)
  and defaults to a sensible block: continue from the day's last entry, otherwise
  start at the configured workday start. Two presets — **Start of day** and
  **Last hour** — override it in one click.
- Start with Windows no longer flashes a console window for source runs (hidden
  `start_timecapture.vbs`); packaged runs still use the exe with `--minimized`.
  If Windows refuses the change, settings are not saved, the checkbox resets, and
  a warning explains why.
- The single-instance lock no longer allows age-based stealing.

## Data

- Schema is unchanged at v5. No migration, no data loss, fully backward compatible
  with a v1.7.5 database.
- Daily backups (`Backups/timecapture-YYYY-MM-DD.db`, 14 kept) continue unchanged.

## Reliability fixes carried in this release

- Session recovery after a crash or cancelled logoff: the interrupted block is
  offered for review and the app is left paused.
- A failed database write no longer drops the block; the timer is re-armed and
  the write retried.
- Save & End Day queues a trailing partial block instead of discarding it.
- A damaged database is preserved (`*.damaged-<timestamp>`) and only restored
  from a backup; the app refuses to start rather than create an empty database.

## Rollback

Restore the previous `timecapture` folder and your v1.7.5 database. The schema
did not change, so a v1.7.5 build opens a v1.8.0 database without conversion.
Entries created by v1.8.0 remain readable.
