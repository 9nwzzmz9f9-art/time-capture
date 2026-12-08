# Database Schema

The current SQLite schema version is **5**, stored in `PRAGMA user_version`.

Every connection enables `foreign_keys`, uses `journal_mode = WAL`, and waits up to 10 seconds on a locked database (`busy_timeout`).

Timestamps are local-timezone ISO-8601 text with the UTC offset. Interval and activity start/end times are stored to the second; `created_at` and `resolved_at` values written by capture and logging are stored to the microsecond.

## Where the files live

All runtime paths are resolved from the application home folder:

- `TIMECAPTURE_HOME`, when that environment variable is set (`~` is expanded);
- otherwise the folder containing the executable in a packaged build;
- otherwise the repository root when running from source.

| Item | Location | Configurable |
|---|---|---|
| Database | `Database/timecapture.db` | Yes, `database_location` in settings; a relative path is resolved against the home folder |
| Settings | `Config/settings.json` | No |
| Backups | `Backups/` | No; always under the home folder, even when the database is moved |
| Logs | `Logs/` | No |

Application settings live in `Config/settings.json`, not in SQLite, because the app must resolve the database path before opening the database.

## `activities`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key (autoincrement) |
| `start_time` | TEXT, not null | Start timestamp |
| `end_time` | TEXT, not null | End timestamp |
| `duration_minutes` | REAL, not null, `>= 0` | Minutes allocated to this project row, rounded to 4 decimals |
| `project` | TEXT, not null | Project name captured at time of entry |
| `notes` | TEXT, not null, default `''` | Optional raw activity description for this project row; blank remains blank in storage |
| `created_at` | TEXT, not null | Timestamp shared by rows created in one save batch |
| `interval_id` | INTEGER, nullable | Capture interval this row was logged against; null for manual rows and older rows |
| `source` | TEXT, not null, default `'automatic'` | Origin marker: `automatic` or `manual` |
| `task` | TEXT, not null, default `''` | Optional project-specific task; blank for projects/records without a task |

On a newly created database `interval_id` is declared `REFERENCES capture_intervals(id)`. On a database that gained the column through migration it is a plain `INTEGER` with no foreign-key constraint.

A row logged against a capture interval copies that interval's `start_time` and `end_time`. When several projects are selected, each gets its own row with an equal share of the interval's worked minutes.

A manual backfill is represented by normal activity rows with `source = 'manual'` and `interval_id = NULL`. This keeps manual time in the same ledger without creating or shifting fixed scheduled capture intervals.

### Editing and deleting rows

Only `project`, `task` and `notes` can be changed after a row is saved. Start time, end time and duration are never edited in place; a wrong time is fixed by deleting the entry and entering it again.

Deleting a row:

- **Manual row** (`interval_id` is null): only that row is deleted.
- **Row from a capture interval**: every activity row for that interval is deleted, and the interval returns to `pending` with `resolved_at` cleared and `excluded_minutes` reset to 0, so it can be logged again.

Both cases run in a single transaction.

## `capture_intervals`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key (autoincrement) |
| `start_time` | TEXT, not null | Scheduled/partial interval start |
| `end_time` | TEXT, not null | Scheduled/partial interval end |
| `status` | TEXT, not null, default `'pending'` | `pending`, `logged`, or `skipped` (enforced by a CHECK constraint) |
| `created_at` | TEXT, not null | Creation timestamp |
| `resolved_at` | TEXT, nullable | Time the interval was logged or skipped; null while pending |
| `excluded_minutes` | REAL, not null, default 0, `>= 0` | Non-worked minutes excluded when the interval was logged |

`start_time` + `end_time` is unique so the same completed automatic interval is not queued twice.

### Status values

- **`pending`**: the interval has ended and is waiting to be logged or skipped. New intervals are always created as pending. An interval also returns to pending when one of its activity rows is deleted.
- **`logged`**: activity rows were saved against the interval. `resolved_at` and `excluded_minutes` are set in the same transaction as the rows are inserted.
- **`skipped`**: the interval was dismissed without logging any time (Skip This, Skip Remaining, or the sleep prompt). It has no activity rows.

Only a pending interval can be logged or skipped.

### Interval invariant

An interval's activity minutes equal its worked minutes: the sum of `duration_minutes` across its rows equals the interval length minus `excluded_minutes`. `excluded_minutes` must be less than the interval length.

The capture prompt splits the worked minutes evenly across the selected projects. When `excluded_minutes` is non-zero, the database also checks the total and refuses the save if it differs by more than 0.005 minutes. Deleting one row of an interval deletes all of them, so an interval is either fully logged or not logged at all.

## `projects`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key (autoincrement) |
| `name` | TEXT, not null | Unique case-insensitive project name |
| `active` | INTEGER, not null, default 1 | Active flag (0 or 1) |
| `created_at` | TEXT, not null | First insertion timestamp |

The table mirrors the project names in `ProjectList.xlsx`; the workbook remains the human-editable project-name source.

## `settings`

| Column | Type | Purpose |
|---|---|---|
| `key` | TEXT | Primary key |
| `value` | TEXT, not null | Value |

A key/value table for database-scoped state. It currently holds the capture session state used to recover after an unclean shutdown:

| Key | Value |
|---|---|
| `session_state` | `idle`, `running`, or `paused` |
| `session_active_start` | Start of the block in progress, or blank |

## Indexes

| Index | Columns |
|---|---|
| `idx_activities_start_time` | `activities(start_time)` |
| `idx_activities_project` | `activities(project)` |
| `idx_activities_project_task` | `activities(project, task)` |
| `idx_activities_interval_id` | `activities(interval_id)` |
| `idx_capture_intervals_status_start` | `capture_intervals(status, start_time)` |

## Migration behavior

- v1 -> v2 added `activities.interval_id`, `capture_intervals`, and supporting indexes.
- v2 -> v3 added `activities.source TEXT NOT NULL DEFAULT 'automatic'`.
- v3 -> v4 added `activities.task TEXT NOT NULL DEFAULT ''`.
- v4 -> v5 added `capture_intervals.excluded_minutes REAL NOT NULL DEFAULT 0` (v1.7.5).

The code does not run numbered migration steps. Every time the database is opened it creates any missing tables and indexes, adds any missing column from the list above, and then sets `user_version` to 5. Opening an older database therefore upgrades it in place without deleting or rewriting existing activity rows. Existing records receive `source = 'automatic'`, `task = ''` and `excluded_minutes = 0` as applicable.

## Backups and recovery

### Daily backups

At launch, before the database is opened (and therefore before any migration), Time Capture runs `PRAGMA quick_check`. If the database is healthy it writes a backup to:

```text
Backups/timecapture-YYYY-MM-DD.db
```

- One backup per day: an existing backup for today is not replaced.
- The newest **14** dated backups are kept; older ones are deleted.
- Backups use the SQLite backup API, so they are consistent while the database is in WAL mode. Each backup is converted to `journal_mode = DELETE` so it is a single self-contained file with no `-wal`/`-shm` files.
- The copy is written to a `.tmp` file first and renamed only when complete, so a failed backup never overwrites an earlier good one.
- A backup failure is logged and startup continues.

There is no backup on first run, when the database does not exist yet.

### Damaged database

If the integrity check reports damage, or the database cannot be opened as SQLite, Time Capture looks for the newest backup in `Backups/` that itself passes `quick_check`.

- **Usable backup found**: the user is asked whether to restore it or quit. On restore, the damaged file is renamed to `<name>.damaged-<YYYYMMDD-HHMMSS>` in the same folder (for the default name, `timecapture.db.damaged-…`), and any `-wal` / `-shm` files beside it are renamed to match (so a stale WAL cannot be replayed into the restored copy). Nothing is deleted. The backup is then copied into place. Time logged after the backup was taken is not in the restored copy.
- **No usable backup**: nothing is touched and Time Capture closes after showing where the damaged file and the backups folder are.

A locked or unreadable database is not treated as damage; restoring a backup would not fix it.

### Unreadable settings file

If `Config/settings.json` is not valid JSON, is not a JSON object, or contains invalid values, it is renamed to `settings.json.bad-<YYYYMMDD-HHMMSS>` in the same folder and defaults are used. If the rename fails, the original file is left untouched and defaults are used for that session only.

## Note semantics

Multiple projects create separate `activities` rows, so each project stores its own raw note.

Deterministic summaries calculate an **effective note** at read time. A raw blank note inherits only when the same Project + Task existed in the immediately preceding contiguous chronological entry. For taskless projects, the task key is blank, preserving the original project-only rule. Manual entries participate in that chronology. Raw database values are never rewritten by consolidation.


## Task list source

Task choices are configuration data rather than a separate task-management database. They are read from the optional **Tasks** worksheet in `ProjectList.xlsx`, with columns `Project` and `Task`. The captured task text is stored directly on each activity row so historical records remain stable even if the workbook list changes later.
