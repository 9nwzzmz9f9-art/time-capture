# Changelog

## v1.9.1 — Round-number capture prompts (2026-12-17)

- The first capture prompt after starting the day or resuming from a pause lands on the next round boundary for the configured interval (:00/:15/:30/:45 with 15-minute intervals; :00/:30 with 30) instead of one full interval after whenever the clock was started.
- Starting the clock less than a minute before a boundary rolls the first prompt to the following boundary, so no sub-minute blocks are queued.
- Crash recovery restores the interrupted block only up to its scheduled grid boundary, so an outage can no longer overstate captured time.
- No database migration: a v1.9.0 database opens directly.

## v1.9.0 — Install and update from GitHub (2026-12-08)

- Distributed as source from a public GitHub repository; MIT licence, third-party notices in `THIRD-PARTY.md`.
- `setup_windows.bat` checks Python 3.12+, warns about OneDrive and long paths (where PySide6 breaks), and creates Desktop and Start Menu shortcuts.
- New `update_timecapture.bat`: one double-click pulls the latest version, reinstalls dependencies only when `requirements.txt` changed, and offers to restart. Refuses to run while the app is open or if the folder is not a git checkout.
- In-app update notice: a one-line banner plus a tray notification when a newer tagged release exists. Checks at most once per 24 hours, never blocks startup, stays silent when offline, and runs only when Settings → **Check for updates** is enabled. Dismissing a version stops it recurring; a newer version still appears.
- Releases must be tagged: the notice compares the running `__version__` against the highest version tag, so an untagged release is invisible to users.
- CI now fails when `pyproject.toml` and `src/timecapture/__init__.py` disagree on the version.

## v1.8.0 — Correct and navigate logged time (2026-12-07)

- The work week is now Saturday–Friday: week totals, the on-screen day tiles, and the **Export This Week** range all use it.
- Weekly export filename is `TimeCapture_Week_<saturday>_to_<friday>.xlsx`.
- Weekly auto-export fires when a Friday **Save & End Day** closes the Saturday–Friday week; ending the day on Saturday or Sunday catches up on the week that just finished.
- New **Edit Entries** dialog (tray menu and main window) corrects the project, task and notes of a logged entry. Times cannot be edited; delete and re-enter instead.
- Deleting an entry that came from a capture interval deletes all of that interval's rows and returns the interval to pending.
- Sleep/wake detection: a 60 s heartbeat; a gap of 180 s or more while running offers to skip the pending intervals entirely inside the sleep window. Nothing is skipped without confirmation.
- The Add Time dialog sizes itself to the available screen and fits 1366×768 at 125 % scaling.
- Start with Windows no longer flashes a console window: source runs launch through a hidden `start_timecapture.vbs`; packaged runs still use the exe with `--minimized`.
- If Windows refuses the Start with Windows registry change, settings are not saved, the checkbox is reset, and a warning explains why.
- The single-instance lock no longer allows age-based stealing.
- CI: GitHub Actions runs the full test suite on Linux and Windows.

## v1.7.5 — Exclude non-worked time (2026-11-09)

- Optional per-interval excluded minutes in routine logging and Save & End Day.
- Same fixed interval schedule and project/task/note workflow; worked minutes split evenly.
- Backward-compatible SQLite schema v5 migration adding `capture_intervals.excluded_minutes`.
- Raw Data audit column; consolidated ranges annotate exclusions rather than implying exact work spans.
- A source-only rollback script is included in the updater to preserve newly logged data.


## v1.7.4 — Open Export Folder After Manual Export

- After successful **Export This Week** or **Export…**, opens the configured export directory in File Explorer.
- Also opens the export directory for any explicitly requested full-history export.
- Automatic background exports (including Friday End Day and master updates after logging) remain silent and do not open File Explorer.
- Failure to open the directory is logged but does not mark an otherwise successful Excel export as failed.
- No changes to the database, workbook contents, export naming, schedule, or consolidation.


## v1.7.3 — Scrolling and Work-Details Visibility

- Fixed Add Time layout: a single scrolling work region makes Task and Note fields reachable; the project chooser no longer expands at the expense of work details.
- Kept Add Time action buttons visible while scrolling.
- Automatically brings newly selected project work details into view, including after task selection.
- When work details overflow, scrolling over project selection moves the work-details region by default; Shift+wheel (or the project scrollbar/filter) still browses projects.
- Prevented mouse-wheel movement from unintentionally changing a closed Task or Note dropdown.
- No data model, capture schedule, or Excel export changes.

## v1.7.2 — Consolidated Summary Layout

- Reordered Consolidated Summary columns to Project, Task, Hours, Note, Time Ranges.
- Added prominent daily headers and shaded project header rows containing daily project totals.
- Added task subtotal/header rows while preserving exact-note consolidation and audit time ranges.
- Removed repeated project names from note-level detail rows.
- Kept Raw Data unchanged.

## v1.7.1 — Main Window End Day

- Added a manual **End Day** button to the main Time Capture window.
- The button is enabled while Active or Paused and disabled while Idle.
- Ending while Active uses the existing safe End Day path: the current partial interval is queued for Pending Review, reminders stop, and the app returns to Idle.
- Ending while Paused simply stops the workday; existing pending intervals remain pending.
- Existing Friday weekly-export behavior is unchanged.
- No database migration or scheduler change.

## v1.7.0 — Project Tasks

- Added optional project-specific Task dropdowns sourced from a `Tasks` worksheet in `ProjectList.xlsx`.
- Projects with no configured tasks retain the existing Project -> Note workflow with no extra control.
- Added `activities.task` with backward-compatible schema migration to version 4; historical rows keep a blank task.
- Same as Last now restores Project + Task + Note.
- Same-day note history is scoped to Project + Task when a task is selected.
- Blank-note continuation now requires the same Project + Task in the immediately preceding contiguous interval.
- Manual Add Time supports the same project-specific task selections.
- Deterministic consolidation and summaries now group Day -> Project -> Task -> Note.
- Raw Data export now includes a Task column, and Consolidated Summary includes task groupings/subtotals.
- Existing ProjectList workbooks receive a blank Tasks worksheet on startup when writable.

## v1.6.1 — Project Selection Performance

- Fixed lag when selecting or deselecting projects in the logging prompt.
- Project checkbox changes now add/remove only the affected note block instead of rebuilding the entire Notes pane.
- Existing note text and controls for other selected projects remain intact during selection changes.
- No database, scheduler, export, or capture-behavior changes.

## v1.6.0 — UI Refresh

- Redesigned the main window as a compact cream/teal vertical widget.
- Added a fixed Segoe UI visual theme with accessible contrast and consistent 44px+ controls.
- Reworked the logging prompt into a two-pane project/notes layout.
- Added selected-project highlighting and real checkbox controls.
- Added clickable same-day note chips beneath each project-specific note combo box.
- Kept Skip Remaining as a tertiary footer action with the pending count.
- Consolidated export actions into one Export menu on the main window.
- Removed the obsolete theme selector from Settings; the v1.6 appearance is fixed.
- No database, capture, export-data, consolidation, or scheduler changes.

All notable Time Capture changes are summarized here.

## v1.5.1 - Same-day note reuse and simplified Excel export

- Replaced per-project plain note inputs with editable/searchable dropdowns.
- Each project shows only unique nonblank notes already entered for that project on the selected date.
- Manual/backfilled entries participate in the same same-day note history.
- Free typing and blank notes remain supported; the strict blank-note continuation rule is unchanged.
- Simplified weekly and filtered workbooks to two sheets: **Consolidated Summary** and **Raw Data**.
- Consolidated Summary is organized Day -> Project -> Note with merged contiguous ranges, note totals, project subtotals, daily totals, and an overall period total.
- Raw Data now includes the internal `Source` field (`automatic` / `manual`) for auditing.
- No database migration is required.

## v1.5.0 - Manual time entry / backfill

- Added **Add Time** to the main window and tray menu for repairing missed work periods.
- Manual entries use the same `activities` ledger and support multiple projects with separate notes.
- Added internal `activities.source` traceability (`automatic` / `manual`) with a backward-compatible schema migration to version 3.
- Manual time is included in daily/weekly totals, deterministic consolidation, raw exports, and summary exports.
- Added explicit overlap warnings for existing logged activity and pending capture intervals; saving overlapping time requires **Add Anyway**.
- Manual entry never changes the fixed interval timeline or reminder schedule.
- Manual and automatic activity consolidate together when project/note and chronology match.

## v1.4.0 - Per-project notes and deterministic summaries

- Added one note field per selected project while preserving equal time allocation.
- Blank notes inherit only from the same project in the immediately preceding contiguous interval.
- Skipped intervals, gaps, project switches, and day changes break continuation.
- Added deterministic Date -> Project -> Note consolidation and contiguous time-range merging.
- Added in-app Weekly Summary with Daily and Detailed / Audit tabs and clipboard copy.
- Weekly and filtered exports now add Daily Summary and Detailed Summary worksheets while preserving the raw Time Capture Log sheet.
- Existing SQLite data remains valid; no schema migration is required.

## v1.3.2 - Clickable reminder notifications

- Clicking a Windows notification now opens or foregrounds the pending activity logging popup.
- Notification clicks fall back to the main Time Capture window when there is no pending interval.
- No database migration required.

## v1.3.1 - Bulk pending skip

- Added **Skip Remaining...** when multiple intervals are pending.
- Added **Skip & End Day** for clearing forgotten late-day intervals and returning to Idle.
- Bulk skip changes only pending interval records; logged activity remains untouched.

## v1.3 - Weekly automation export

- Added **Export This Week** to the main window and tray menu.
- Added predictable weekly filenames: `TimeCapture_Week_YYYY-MM-DD_to_YYYY-MM-DD.xlsx`.
- Added optional automatic Friday export after **Save & End Day**.
- Defers the Friday automation file while older pending intervals remain unresolved.
- Deferred weekly export survives an application restart.

## v1.2.1 - Weekly display patch

- Added Monday-Friday daily logged-hour breakdown to the **This Week** card.
- Retained a simple weekly total without target or remaining-hours calculations.

## v1.2 - Usability and polish

- Simplified main-window status wording.
- Renamed **Next boundary** to **Next reminder**.
- Added the **Keep working. We'll keep track.** subtitle.
- Added the current-week hours card.
- Reduced reminder-window height.
- **Same as Last** now copies projects and notes.
- Added **Save & End Day** behavior.

## v1.1 - Fixed intervals and filtered exports

- Decoupled reminder response time from the capture clock.
- Added durable pending capture intervals and schema version 2.
- Added date-range and preset Excel exports.
- Included the Excel AutoFilter repair fix from the alpha version.

## v1.0 - Initial alpha

- Windows tray application.
- SQLite activity storage.
- Project workbook support.
- 30-minute reminders.
- Multi-project allocation.
- Excel master export.
- Settings, logs, tray commands, and PyInstaller build support.