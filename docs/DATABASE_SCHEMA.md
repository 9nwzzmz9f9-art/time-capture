# Database Schema

The current SQLite schema version is **4**, stored in `PRAGMA user_version`.

## `activities`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key |
| `start_time` | TEXT | Local timezone ISO-8601 start timestamp |
| `end_time` | TEXT | Local timezone ISO-8601 end timestamp |
| `duration_minutes` | REAL | Allocation assigned to this project row |
| `project` | TEXT | Project name captured at time of entry |
| `task` | TEXT | Optional project-specific task classification; blank for projects/records without a task |
| `notes` | TEXT | Optional raw activity description for this project row; blank remains blank in storage |
| `created_at` | TEXT | Timestamp shared by rows created in one save batch |
| `interval_id` | INTEGER / nullable | Reference to the originating automatic capture interval; manual/legacy rows can be null |
| `source` | TEXT | Internal origin marker: `automatic` or `manual` |

A manual backfill is represented by normal activity rows with `source = 'manual'` and `interval_id = NULL`. This keeps manual time in the same ledger without creating or shifting fixed scheduled capture intervals.

## `capture_intervals`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key |
| `start_time` | TEXT | Scheduled/partial interval start |
| `end_time` | TEXT | Scheduled/partial interval end |
| `status` | TEXT | `pending`, `logged`, or `skipped` |
| `created_at` | TEXT | Creation timestamp |
| `resolved_at` | TEXT / nullable | Time the pending interval was logged or skipped |

`start_time` + `end_time` is unique so the same completed automatic interval is not queued twice.

## `projects`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key |
| `name` | TEXT | Unique case-insensitive project name |
| `active` | INTEGER | Active flag |
| `created_at` | TEXT | First insertion timestamp |

The table mirrors the project names in `ProjectList.xlsx`; the workbook remains the human-editable project-name source.

## `settings`

A simple key/value table is reserved for database-scoped metadata. Operational application settings currently live in `Config/settings.json` because the app must resolve the database path before opening SQLite.

## Migration behavior

- v1 -> v2 added `activities.interval_id`, `capture_intervals`, and supporting indexes.
- v2 -> v3 adds `activities.source TEXT NOT NULL DEFAULT 'automatic'`.
- v3 -> v4 adds `activities.task TEXT NOT NULL DEFAULT ''`.

Opening an older database performs these additions in place without deleting or rewriting existing activity rows. Existing records receive `source = 'automatic'` and `task = ''` as applicable.

## Note semantics

Multiple projects create separate `activities` rows, so each project stores its own raw note.

Deterministic summaries calculate an **effective note** at read time. A raw blank note inherits only when the same Project + Task existed in the immediately preceding contiguous chronological entry. For taskless projects, the task key is blank, preserving the original project-only rule. Manual entries participate in that chronology. Raw database values are never rewritten by consolidation.


## Task list source

Task choices are configuration data rather than a separate task-management database. They are read from the optional **Tasks** worksheet in `ProjectList.xlsx`, with columns `Project` and `Task`. The captured task text is stored directly on each activity row so historical records remain stable even if the workbook list changes later.
