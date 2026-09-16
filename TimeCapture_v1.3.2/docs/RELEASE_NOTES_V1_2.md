# Time Capture v1.2 Beta - Release Notes

## Purpose

Version 1.2 is a usability and polish update based on two additional weeks of daily use. It keeps the v1.1 fixed-interval and export architecture unchanged.

## Main window

- Replaced implementation-oriented wording with **Status: Active / Paused / Idle**.
- Renamed **Next boundary** to **Next reminder**.
- Changed the subtitle to **Keep working. We'll keep track.**
- Added **This Week**, showing total logged hours for the current Monday-through-Friday workweek.
- Rebalanced the layout so the weekly total uses previously empty space.

## Reminder window

- Reduced the default and minimum window height.
- **Same as Last** now copies both the previous project selection and previous notes.
- The notes box receives focus after Same as Last so the copied text can be edited immediately.
- Renamed **End Day** to **Save & End Day**.
- **Save & End Day** validates the current project selection, saves the displayed interval, and ends the active capture session in one action.
- Save & End Day does not create a new partial interval after the displayed final interval. Other already-pending intervals are preserved.

## Data and compatibility

- No SQLite schema change.
- Existing activities, pending intervals, settings, project list, exports, and logs are preserved.
- Existing v1.1 filtered export behavior is unchanged.
- Includes the v1.1 Windows short-path verification test fix.

## Verification

The portable core suite contains 13 tests covering configuration paths, database migration, fixed interval behavior, project updates, Excel exports, weekly-hour totals, and Same as Last context retrieval. The updater also imports the revised PySide6 UI modules on the target Windows machine.
