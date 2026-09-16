# Architecture

Time Capture is a local-first, event-driven Windows tray application. UI classes emit user intent; the controller owns workflow state and coordinates persistence, scheduling, projects, exports, and interruption handling.

```text
PySide6 UI
  |-- Control Window
  |-- Reminder Dialog
  |-- Add Project Dialog
  |-- Settings Dialog
  |-- Export Dialog
  |-- System Tray
          |
          v
Application Controller
  |-- Fixed Interval Timeline
  |-- Reminder Scheduler (QTimer)
  |-- Interruption Guard
  |-- Project Manager
  |-- Database Manager
  |-- Excel Exporter
  |-- Config Manager
  |-- Logging / Crash Handling
```

## Core responsibilities

- **Application Controller**: owns `idle`, `running`, and `paused` state; closes scheduled intervals; manages pending review; coordinates Save, Skip, Save & End Day, weekly exports, and UI refresh.
- **Fixed Interval Timeline**: maintains the independent capture clock. Reminder response time does not alter scheduled boundaries.
- **Reminder Scheduler**: schedules Qt callbacks for the next timeline boundary.
- **Interruption Guard**: can defer reminder presentation when the foreground application is full-screen.
- **Project Manager**: keeps `ProjectList.xlsx` authoritative for selectable project names and mirrors active projects into SQLite.
- **Database Manager**: owns schema initialization/migration and transactional activity / interval writes using `sqlite3`.
- **Excel Exporter**: generates the full-history workbook, filtered exports, and predictable weekly automation files.
- **Config Manager**: manages `Config/settings.json` and resolves portable or absolute runtime paths.

## Key design decisions

1. SQLite is the authoritative activity ledger.
2. Excel export failures cannot erase captured activity because database writes occur first.
3. Completed time blocks are durable `capture_intervals` with `pending`, `logged`, or `skipped` status.
4. Missed reminders queue; they do not stretch or move future time boundaries.
5. Multiple selected projects divide the interval allocation evenly and create separate activity rows.
6. Project names are copied to historical activity rows so later project-list changes do not rewrite history.
7. Only explicit timeline actions such as Start Day, Pause, Resume, End Day, or Exit change the active capture timeline.
8. The Friday automation export is deferred while pending intervals remain to avoid triggering downstream automation with an incomplete week.
9. Runtime data is local and portable; cloud sync is optional and occurs only through user-selected folders such as OneDrive.

## State model

```text
IDLE --Start Day--> RUNNING --Pause--> PAUSED
 ^                    |  ^               |
 |                    |  |               |
 +------End Day-------+  +----Resume-----+
```

While `RUNNING`, every elapsed scheduled boundary closes a capture block into SQLite as `pending`. The UI can then resolve pending blocks independently of the active capture clock.
