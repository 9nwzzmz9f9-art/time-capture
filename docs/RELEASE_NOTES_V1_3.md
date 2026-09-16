# Time Capture v1.3 Beta - Weekly Automation Export

## Purpose

Version 1.3 adds a predictable weekly export intended for OneDrive and downstream automation workflows without changing the core activity-capture model.

## Export This Week

A new **Export This Week** command is available from the main window and system tray.

- Exports Monday through Friday for the current workweek.
- Uses the configured Export folder.
- Uses a predictable filename:

```text
TimeCapture_Week_2026-08-10_to_2026-08-14.xlsx
```

- Regenerating the same week replaces that week's file instead of creating numbered copies.
- The master `TimeCaptureLog.xlsx` remains separate and continues to contain full history.

## Automatic Friday export

Settings now includes:

**Automatically export the current workweek when Friday ends**

This setting is enabled by default for v1.3.

When enabled:

1. The user logs the final Friday interval and chooses **Save & End Day**.
2. Time Capture saves the interval and ends the capture session normally.
3. If no intervals remain pending, Time Capture writes the weekly Monday-Friday export.
4. If pending intervals remain, the weekly export is deferred so an incomplete automation file is not created.
5. After the final pending interval is logged or skipped, the weekly export is created automatically.
6. A deferred weekly export survives an application restart through a small setting stored in `Config/settings.json`.

If the weekly file cannot be written (for example, because it is open in Excel), the export remains pending and can be retried with **Export This Week**.

## OneDrive / automation workflow

The weekly export is a normal `.xlsx` file. The Export folder can be set to a locally synced OneDrive folder in Settings. Time Capture itself does not connect to OneDrive, Copilot, or Power Automate; it simply creates the predictable local file for those tools to consume.

## Data and compatibility

- No SQLite schema change.
- Existing activities, projects, pending intervals, settings, and exports are preserved.
- Existing v1.2.1 behavior is otherwise unchanged.
