# Database Schema

The current SQLite schema version is **2**, stored in `PRAGMA user_version`.

## `activities`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key |
| `start_time` | TEXT | Local timezone ISO-8601 start timestamp |
| `end_time` | TEXT | Local timezone ISO-8601 end timestamp |
| `duration_minutes` | REAL | Allocation assigned to this project row |
| `project` | TEXT | Project name captured at time of entry |
| `notes` | TEXT | Optional raw activity description for this project row; blank remains blank in storage |
| `created_at` | TEXT | Timestamp shared by rows created in one save batch |
| `interval_id` | INTEGER / nullable | Reference to the originating capture interval |

## `capture_intervals`

| Column | Type | Purpose |
|---|---|---|
| `id` | INTEGER | Primary key |
| `start_time` | TEXT | Scheduled/partial interval start |
| `end_time` | TEXT | Scheduled/partial interval end |
| `status` | TEXT | `pending`, `logged`, or `skipped` |
| `created_at` | TEXT | Creation timestamp |
| `resolved_at` | TEXT / nullable | Time the pending interval was logged or skipped |

`start_time` + `end_time` is unique so the same completed interval is not queued twice.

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

Opening an older v1 database automatically adds `activities.interval_id`, creates `capture_intervals`, adds indexes, and sets schema version 2 without deleting existing activities or projects.

## v1.4 note semantics

No schema migration is required for v1.4. Multiple projects already create separate `activities` rows, so each row can store its own note without changing the table.

Deterministic summaries calculate an **effective note** at read time. A raw blank note inherits only when the same project existed in the immediately preceding contiguous interval. Raw database values are never rewritten by consolidation.
