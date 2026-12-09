# Time Capture

**Current version: v1.9.0**

Time Capture is a lightweight Windows desktop application for capturing work activity in fixed intervals without reconstructing the day later. It runs primarily from the Windows system tray and stores activity locally in SQLite.

The design goal is intentionally narrow: answer **"What have you been working on?"** every so often, then let the captured activity feed support timesheets and downstream automation.

## Install

1. Install [Python 3.12+](https://www.python.org/downloads/windows/) (tick **Add python.exe to PATH**) and [Git for Windows](https://git-scm.com/download/win).
2. `git clone https://github.com/9nwzzmz9f9-art/time-capture.git C:\TC\TimeCapture`
3. Double-click `setup_windows.bat` in that folder. It adds Desktop and Start Menu shortcuts.

## Updating

1. Exit Time Capture from the tray, then double-click `update_timecapture.bat`.
2. Or run `git pull`, then re-run `setup_windows.bat` if `requirements.txt` changed.

Time Capture shows a one-line notice when a newer version is out (Settings → **Check for updates** turns it off). Your data lives in this folder, is gitignored, and is never touched by an update.

## Exclude non-worked time (v1.7.5)

In the normal 30-minute reminder, **Exclude non-worked time** is off by default.
Check it if you were away for part of that capture interval, then enter how many
minutes were not worked (for example, 15). The prompt shows the minutes that will
be logged. **Save** and **Save & End Day** both use the adjusted amount.

- The original scheduled interval stays unchanged and the next reminder does not move.
- Only worked minutes are allocated equally across selected projects. Weekly/daily totals use these reduced allocations.
- To exclude an *entire* interval, continue using **Skip This**.
- The database preserves the excluded minutes once per scheduled capture interval.
- **Raw Data** retains the original eight columns and appends `Interval Excluded (min)`.
  For multiple projects sharing one interval this last value repeats, **so do not sum it across rows**.
- The Consolidated Summary and detailed audit include labels such as
  `2:00 PM–2:30 PM (15 min excluded)`; they do **not** pretend to know which part
  of the interval was missed. Partially excluded ranges are kept distinct.
- The automatic Friday export and other export paths retain their normal behavior.

**Rollback:** the v1.7.5 update ZIP includes a separate `rollback_v1_7_5.bat`.
Run it after exiting Time Capture to restore your previous application source.
It intentionally **does not restore the old database**, so time logged since the
update is not lost. The previous version may not display exclusion annotations,
but saved worked hours remain correct.

## Current features

- Windows tray application built with Python and PySide6.
- Fixed capture intervals that do not drift when reminders are answered late.
- Durable pending interval queue stored in SQLite.
- Multi-project selection with equal time allocation.
- Per-project notes when an interval is split across multiple projects.
- Optional project-specific **Task** dropdowns sourced from the `Tasks` worksheet in `ProjectList.xlsx`.
- Editable per-project note dropdowns showing unique notes already used for that project on the same date.
- Manual **Add Time** backfill for missed work without changing the fixed reminder schedule.
- **Same as Last** copies the previous project selection, task, and effective note for each project.
- **Save & End Day** logs the displayed interval and stops the workday.
- A manual **End Day** button on the main window stops capture immediately and leaves any current partial interval in Pending Review.
- **Skip Remaining** clears a backlog of pending intervals in one action.
- Pause / resume support.
- Current Saturday-Friday work week hours shown by day and as a weekly total.
- Full-history Excel master export.
- Filtered exports by common date ranges or custom range.
- Deterministic Date -> Project -> Task -> Note consolidation with daily and detailed/audit views.
- Predictable **Export This Week** workbook with a human-readable **Consolidated Summary** plus auditable **Raw Data**.
- Optional automatic Friday weekly export after the final pending interval is resolved.
- Project list maintained through `ProjectList.xlsx` and the in-app Add Project command.
- Full-screen presentation reminder deferral.
- Local logging and crash diagnostics.

## Data model

SQLite is the authoritative activity history. Excel files are outputs, not the primary database.

A completed interval can create multiple activity rows when more than one project is selected. The `Hours` value in the Excel export is therefore the authoritative project allocation; do not infer project hours only from Start and End times.

See [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) for the current schema.

## Quick start on Windows

> **Use a short local path.** PySide6 contains deeply nested package files and can hit Windows path-length limits when installed under a long OneDrive path. `C:\TC\TimeCapture` is a good development location.

1. Clone this repository to a short local folder (see [Install](#install)).
2. Double-click `setup_windows.bat` once.
3. Double-click the **Time Capture** shortcut or `run_timecapture.bat`.
4. Use the system-tray icon and select **Start Day**.
5. On first launch, Time Capture creates its runtime folders, `Config/settings.json`, a blank `ProjectList.xlsx`, and the SQLite database as needed.

For startup troubleshooting, run `diagnose_startup.bat` instead.

## Daily workflow

With a 30-minute interval, starting the day at 8:00 AM creates fixed blocks such as:

```text
8:00-8:30
8:30-9:00
9:00-9:30
9:30-10:00
```

Answering the 8:30 reminder at 8:47 does not move the later boundaries. Missed completed intervals remain pending until they are logged or skipped.

The normal end-of-day workflow is:

```text
Select project(s)
      ->
Select task(s), when configured
      ->
Enter/edit notes
      ->
Save & End Day
```

If the app was accidentally left running and many intervals accumulated, use **Skip Remaining...** and optionally **Skip & End Day**.


## Project tasks

`ProjectList.xlsx` contains a second worksheet named **Tasks**. Time Capture creates the blank sheet automatically for existing workbooks when possible. Maintain simple Project/Task pairs there:

| Project | Task |
|---|---|
| Project A | Specifications |
| Project A | Project Management |
| Project B | Design Review |

When a selected project has configured tasks, its logging block shows a required Task dropdown before the optional Note field. Projects with no task rows show no Task control. Restart Time Capture after editing the workbook so the task choices are reloaded.

Same-day note suggestions are scoped to **Project + Task** when a task is selected. Historical activity remains valid with a blank task.

## Manual backfill

The Add Time form has one scrolling work area, so selecting a task does not squeeze its Note field under the footer. The routine logging prompt scrolls selected work details into view. When work details overflow, the mouse wheel can scroll them even while pointing at the project list; use **Shift+wheel**, the project scrollbar, or the project filter to navigate the project list. Closed task/note dropdowns do not change selection from mouse-wheel movement.


Use **Add Time** from the main window or tray menu to backfill work that occurred while the app was paused or not running. Manual entries use the same activity ledger, support multiple projects with separate task selections and notes, and are included in weekly totals, summaries, and exports. The app warns before saving time that overlaps logged activity or a pending capture interval. Manual entry never starts, stops, pauses, resumes, or shifts the fixed capture timeline.

## Edit Entries

To correct a logged entry, open **Edit Entries…** from the tray menu or **Edit entries…** on the main window, select the entry, and choose **Edit…** to change its project, task or notes. Times cannot be edited; **Delete…** the entry and enter it again. Deleting an entry that came from a capture interval deletes every entry for that interval and returns it to Pending review.

## Computer was asleep

If the computer sleeps while the day is running, Time Capture shows **Computer was asleep** on wake when pending intervals fall entirely inside the sleep window. **Skip them** marks those intervals skipped; **Keep them** leaves them pending for review.

## Start with Windows

Turn on **Start with Windows** in Settings. Source runs start through a hidden `start_timecapture.vbs` launcher (no console window); the packaged build starts the exe with `--minimized`.

## Deterministic weekly summaries

Time Capture resolves blank notes only when the same Project + Task was present in the immediately preceding contiguous interval. Projects without configured tasks retain the original project-only continuation behavior. It then groups the effective data by Date -> Project -> Task -> Note, totals the allocated minutes, and merges directly contiguous time ranges for audit. The raw activity rows are never rewritten.

Use **Weekly Summary** for an in-app Daily Summary or Detailed / Audit view, with clipboard copy.

## Weekly automation export

The work week runs Saturday through Friday. **Export This Week** creates a Saturday-through-Friday file using a predictable filename:

```text
TimeCapture_Week_2026-08-15_to_2026-08-21.xlsx
```

When the weekly auto-export setting is enabled, a Friday **Save & End Day** creates the weekly export after all older pending intervals are resolved. If Friday was never ended, ending the day on Saturday or Sunday exports the week that just finished. The export folder can be pointed at a locally synchronized OneDrive folder for downstream Power Automate / Copilot workflows.

The **Consolidated Summary** columns are `Project | Task | Hours | Note | Time Ranges`. Each day has a prominent total header; each project has a shaded total header; named tasks have subtotal rows; and note-level rows retain exact-note totals plus merged/non-contiguous audit ranges. The **Raw Data** sheet is unchanged.

See [docs/AUTOMATION_HANDOFF.md](docs/AUTOMATION_HANDOFF.md) for the workbook format and intended downstream processing.

## Repository safety

This repository is configured to **exclude runtime/user data** that may contain project or client information:

- `ProjectList.xlsx`
- `Config/settings.json`
- `Database/`
- `Exports/`
- `Logs/`
- `Backups/`
- `.venv/`
- build output

Review `git status` before every push. Do not force-add ignored runtime files unless you have intentionally sanitized them.

Runtime data never enters the repository: `Database/`, `Config/settings.json`, `Exports/`, `Logs/`, `Backups/`, `ProjectList.xlsx` and `.venv/` are all ignored, so nothing personal is committed or shared when someone clones the repository. The repository is public and licensed under the MIT License — see `LICENSE`, and `THIRD-PARTY.md` for the libraries it uses.


### Clickable reminder notifications

When a Time Capture Windows notification is clicked and an interval is pending, the activity logging popup is brought to the foreground. If no interval is pending, the main Time Capture window opens instead.

## Development

### Run tests

After setup:

```bat
run_tests.bat
```

Or from a command prompt:

```bat
set PYTHONPATH=%CD%\src
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The v1.7.2 suite includes regression coverage for configuration, database behavior and migration, fixed intervals, bulk pending skip, project/task-specific same-day note history, task dropdown behavior, editable note dropdown behavior, deterministic blank-note continuation, consolidation, the simplified Excel export, weekly totals, and weekly automation exports. Qt UI tests are skipped automatically only in environments where PySide6 is unavailable.

### Build a portable executable

```bat
build_exe.bat
```

The PyInstaller one-folder build is created under:

```text
dist\TimeCapture\
```

The packaged application does not require Python on the recipient machine. Broader organizational distribution should eventually use an approved installer and code signing.

## Project structure

```text
TimeCapture/
├─ .github/workflows/       GitHub Actions tests
├─ Assets/                  Icons/assets placeholder
├─ Config/                  Runtime settings location (settings ignored by Git)
├─ Database/                Runtime SQLite location (contents ignored by Git)
├─ Exports/                 Runtime Excel output (contents ignored by Git)
├─ Logs/                    Runtime logs (contents ignored by Git)
├─ docs/                    Design, architecture, release and automation docs
├─ src/timecapture/         Application source
├─ tests/                   Core automated tests
├─ build_exe.bat            PyInstaller build
├─ diagnose_startup.bat     Console diagnostic launch
├─ run_tests.bat            Test runner
├─ run_timecapture.bat      Normal launch
├─ setup_windows.bat        Creates virtual environment and installs dependencies
├─ update_timecapture.bat   Pulls the latest version (double-click)
├─ TimeCapture.spec         PyInstaller specification
└─ pyproject.toml           Package metadata
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Database schema](docs/DATABASE_SCHEMA.md)
- [Testing](docs/TESTING.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Automation handoff](docs/AUTOMATION_HANDOFF.md)
- [Roadmap](docs/ROADMAP.md)
- [Release process](docs/RELEASE_PROCESS.md)
- [Changelog](CHANGELOG.md)

## Status

The capture workflow is stable in day-to-day use. v1.7.2 refines the **Consolidated Summary** Excel layout for faster timesheet entry: Project -> Task -> Hours is emphasized on the left, with notes and time ranges to the right. Raw Data and the underlying deterministic consolidation logic are unchanged.


## v1.6 UI refresh

Time Capture uses a fixed cream/teal desktop theme. The main control window is a compact weekly-status widget, and the logging prompt uses a two-pane project/notes layout with per-project note history chips. This is a presentation-layer change; capture and storage behavior is unchanged from v1.5.1.

**Export convenience (v1.7.5):** Manually exporting **This Week** or a selected date range opens the destination folder in File Explorer after the workbook is written. Automatic exports stay silent.
