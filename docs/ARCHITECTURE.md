# Architecture

Time Capture is a local-first, event-driven Windows tray application. UI classes emit user intent; the controller owns workflow state and coordinates persistence, scheduling, projects, exports, deterministic consolidation, and interruption handling.

```text
PySide6 UI
  |-- Control Window
  |-- Reminder Dialog (per-project task + notes)
  |-- Weekly Summary Dialog
  |-- Manual Add Time Dialog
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
  |-- Activity Consolidator
  |-- Manual Entry Manager
  |-- Excel Exporter
  |-- Config Manager
  |-- Logging / Crash Handling
```

## Core responsibilities

- **Application Controller**: owns `idle`, `running`, and `paused` state; closes scheduled intervals; manages pending review; coordinates Save, Skip, Save & End Day, summaries, weekly exports, and UI refresh.
- **Fixed Interval Timeline**: maintains the independent capture clock. Reminder response time does not alter scheduled boundaries.
- **Reminder Scheduler**: schedules Qt callbacks for the next timeline boundary.
- **Interruption Guard**: can defer reminder presentation when the foreground application is full-screen.
- **Project Manager**: keeps `ProjectList.xlsx` authoritative for selectable project names, reads optional project-specific tasks from the `Tasks` worksheet, and mirrors active projects into SQLite.
- **Database Manager**: owns schema initialization/migration and transactional activity / interval writes using `sqlite3`.
- **Activity Consolidator**: resolves strict blank-note continuation without rewriting raw data, groups Date -> Project -> Task -> Note, totals allocated minutes, and merges directly contiguous audit ranges.
- **Manual Entry Manager**: validates manual date/time/project input, detects overlaps with logged/pending time, and writes backfill rows to the same activity ledger without interacting with the timeline.
- **Excel Exporter**: generates a full-history Raw Data workbook plus filtered/weekly workbooks containing Consolidated Summary and Raw Data sheets.
- **Config Manager**: manages `Config/settings.json` and resolves portable or absolute runtime paths.

## Key design decisions

1. SQLite is the authoritative activity ledger.
2. Raw notes remain exactly as entered; deterministic summaries calculate effective notes at read/export time.
3. Excel export failures cannot erase captured activity because database writes occur first.
4. Completed time blocks are durable `capture_intervals` with `pending`, `logged`, or `skipped` status.
5. Missed reminders queue; they do not stretch or move future time boundaries.
6. Multiple selected projects divide the interval allocation evenly and create separate activity rows, each with its own optional task and note.
7. Blank-note continuation is allowed only when the same Project + Task existed in the immediately preceding contiguous interval; taskless projects retain the original project-only behavior and no backward search is performed.
8. Project names are copied to historical activity rows so later project-list changes do not rewrite history.
9. Only explicit timeline actions such as Start Day, Pause, Resume, End Day, or Exit change the active capture timeline.
10. The Friday automation export is deferred while pending intervals remain to avoid triggering downstream automation with an incomplete week.
11. Manual backfill is stored in the same activity ledger with `source = manual` and a null `interval_id`; it never creates or shifts scheduled capture intervals.
12. Runtime data is local and portable; cloud sync is optional and occurs only through user-selected folders such as OneDrive.

## State model

```text
IDLE --Start Day--> RUNNING --Pause--> PAUSED
 ^                    |  ^               |
 |                    |  |               |
 +------End Day-------+  +----Resume-----+
```

While `RUNNING`, every elapsed scheduled boundary closes a capture block into SQLite as `pending`. The UI can then resolve pending blocks independently of the active capture clock.
