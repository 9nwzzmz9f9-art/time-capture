from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator, Sequence

from timecapture.exclusion import worked_minutes
from timecapture.models import (
    ActivityInput,
    ActivityRecord,
    CaptureIntervalRecord,
    VALID_ACTIVITY_SOURCES,
)
from timecapture.timeline import TimeInterval


SCHEMA_VERSION = 5
VALID_INTERVAL_STATUSES = {"pending", "logged", "skipped"}
VALID_SESSION_STATES = {"idle", "running", "paused"}
SESSION_STATE_KEY = "session_state"
SESSION_ACTIVE_START_KEY = "session_active_start"
BACKUP_PREFIX = "timecapture-"
DEFAULT_BACKUP_KEEP = 14
_BACKUP_NAME = re.compile(r"^timecapture-(\d{4}-\d{2}-\d{2})\.db$")


class DatabaseManager:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS activities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    duration_minutes REAL NOT NULL CHECK(duration_minutes >= 0),
                    project TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    interval_id INTEGER REFERENCES capture_intervals(id),
                    source TEXT NOT NULL DEFAULT 'automatic',
                    task TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS capture_intervals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK(status IN ('pending', 'logged', 'skipped')),
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    excluded_minutes REAL NOT NULL DEFAULT 0 CHECK(excluded_minutes >= 0),
                    UNIQUE(start_time, end_time)
                );
                """
            )

            columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(activities)").fetchall()
            }
            if "interval_id" not in columns:
                connection.execute("ALTER TABLE activities ADD COLUMN interval_id INTEGER")
            if "source" not in columns:
                connection.execute(
                    "ALTER TABLE activities ADD COLUMN source TEXT NOT NULL DEFAULT 'automatic'"
                )
            if "task" not in columns:
                connection.execute(
                    "ALTER TABLE activities ADD COLUMN task TEXT NOT NULL DEFAULT ''"
                )

            interval_columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(capture_intervals)")
            }
            if "excluded_minutes" not in interval_columns:
                connection.execute(
                    "ALTER TABLE capture_intervals ADD COLUMN excluded_minutes "
                    "REAL NOT NULL DEFAULT 0 CHECK(excluded_minutes >= 0)"
                )

            connection.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_activities_start_time
                    ON activities(start_time);
                CREATE INDEX IF NOT EXISTS idx_activities_project
                    ON activities(project);
                CREATE INDEX IF NOT EXISTS idx_activities_project_task
                    ON activities(project, task);
                CREATE INDEX IF NOT EXISTS idx_activities_interval_id
                    ON activities(interval_id);
                CREATE INDEX IF NOT EXISTS idx_capture_intervals_status_start
                    ON capture_intervals(status, start_time);
                """
            )
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def upsert_project(self, name: str, active: bool = True) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Project name cannot be blank.")
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.connection() as connection:
            connection.execute(
                """
                INSERT INTO projects(name, active, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET active = excluded.active
                """,
                (clean_name, int(active), now),
            )

    def list_projects(self, active_only: bool = True) -> list[str]:
        query = "SELECT name FROM projects"
        parameters: tuple[object, ...] = ()
        if active_only:
            query += " WHERE active = ?"
            parameters = (1,)
        query += " ORDER BY name COLLATE NOCASE"
        with self.connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [str(row["name"]) for row in rows]

    def synchronize_projects(self, names: Sequence[str]) -> None:
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        clean_names = [name.strip() for name in names if name.strip()]
        with self.connection() as connection:
            connection.execute("UPDATE projects SET active = 0")
            for name in clean_names:
                connection.execute(
                    """
                    INSERT INTO projects(name, active, created_at)
                    VALUES (?, 1, ?)
                    ON CONFLICT(name) DO UPDATE SET active = 1
                    """,
                    (name, now),
                )

    def create_capture_interval(self, start_time: datetime, end_time: datetime) -> int:
        if end_time <= start_time:
            raise ValueError("Capture interval end time must be after its start time.")
        with self.connection() as connection:
            return self._insert_capture_interval(connection, start_time, end_time)

    def create_capture_intervals(self, intervals: Sequence[TimeInterval]) -> list[int]:
        """Create several pending capture intervals atomically.

        Duplicates are ignored and return the existing id. If any interval is
        invalid or any write fails, none of the batch is stored.
        """
        if not intervals:
            return []
        with self.connection() as connection:
            return [
                self._insert_capture_interval(
                    connection, interval.start_time, interval.end_time
                )
                for interval in intervals
            ]

    @staticmethod
    def _insert_capture_interval(
        connection: sqlite3.Connection, start_time: datetime, end_time: datetime
    ) -> int:
        if end_time <= start_time:
            raise ValueError("Capture interval end time must be after its start time.")
        start_text = start_time.astimezone().isoformat(timespec="seconds")
        end_text = end_time.astimezone().isoformat(timespec="seconds")
        created_at = datetime.now().astimezone().isoformat(timespec="microseconds")
        connection.execute(
            """
            INSERT OR IGNORE INTO capture_intervals(
                start_time, end_time, status, created_at
            ) VALUES (?, ?, 'pending', ?)
            """,
            (start_text, end_text, created_at),
        )
        row = connection.execute(
            """
            SELECT id FROM capture_intervals
            WHERE start_time = ? AND end_time = ?
            """,
            (start_text, end_text),
        ).fetchone()
        if row is None:
            raise RuntimeError("Unable to create capture interval.")
        return int(row["id"])

    def has_capture_interval_starting_at(self, start_time: datetime) -> bool:
        start_text = start_time.astimezone().isoformat(timespec="seconds")
        with self.connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM capture_intervals WHERE start_time = ? LIMIT 1",
                (start_text,),
            ).fetchone()
        return row is not None

    def set_session_state(self, state: str, active_start: datetime | None) -> None:
        """Persist the capture state so an unclean shutdown can be recovered."""
        if state not in VALID_SESSION_STATES:
            raise ValueError(f"Unknown session state: {state}")
        start_text = (
            active_start.astimezone().isoformat(timespec="seconds")
            if active_start is not None
            else ""
        )
        with self.connection() as connection:
            connection.executemany(
                """
                INSERT INTO settings(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (
                    (SESSION_STATE_KEY, state),
                    (SESSION_ACTIVE_START_KEY, start_text),
                ),
            )

    def get_session_state(self) -> tuple[str, datetime | None]:
        """Return the persisted capture state; ``('idle', None)`` when unknown."""
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT key, value FROM settings WHERE key IN (?, ?)",
                (SESSION_STATE_KEY, SESSION_ACTIVE_START_KEY),
            ).fetchall()
        values = {str(row["key"]): str(row["value"]) for row in rows}
        state = values.get(SESSION_STATE_KEY, "idle")
        if state not in VALID_SESSION_STATES:
            state = "idle"
        active_start: datetime | None = None
        raw_start = values.get(SESSION_ACTIVE_START_KEY, "").strip()
        if raw_start:
            try:
                active_start = datetime.fromisoformat(raw_start)
            except ValueError:
                active_start = None
        return state, active_start

    def pending_interval_count(self) -> int:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS count FROM capture_intervals WHERE status = 'pending'"
            ).fetchone()
        return int(row["count"]) if row is not None else 0

    def oldest_pending_interval(self) -> CaptureIntervalRecord | None:
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT * FROM capture_intervals
                WHERE status = 'pending'
                ORDER BY start_time, id
                LIMIT 1
                """
            ).fetchone()
        return self._interval_from_row(row) if row is not None else None

    def list_capture_intervals(
        self, status: str | None = None
    ) -> list[CaptureIntervalRecord]:
        query = "SELECT * FROM capture_intervals"
        parameters: tuple[object, ...] = ()
        if status is not None:
            if status not in VALID_INTERVAL_STATUSES:
                raise ValueError(f"Unknown capture interval status: {status}")
            query += " WHERE status = ?"
            parameters = (status,)
        query += " ORDER BY start_time, id"
        with self.connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._interval_from_row(row) for row in rows]

    def skip_capture_interval(self, interval_id: int) -> None:
        resolved_at = datetime.now().astimezone().isoformat(timespec="microseconds")
        with self.connection() as connection:
            cursor = connection.execute(
                """
                UPDATE capture_intervals
                SET status = 'skipped', resolved_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (resolved_at, interval_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("The capture interval is no longer pending.")

    def skip_capture_intervals(self, interval_ids: Sequence[int]) -> int:
        """Mark the given intervals as skipped in one transaction.

        Only intervals that are still pending change; returns how many did.
        """
        ids = sorted({int(interval_id) for interval_id in interval_ids})
        if not ids:
            return 0
        resolved_at = datetime.now().astimezone().isoformat(timespec="microseconds")
        with self.connection() as connection:
            cursor = connection.executemany(
                """
                UPDATE capture_intervals
                SET status = 'skipped', resolved_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                ((resolved_at, interval_id) for interval_id in ids),
            )
        return int(cursor.rowcount)

    def skip_all_pending_intervals(self) -> int:
        """Mark every currently pending capture interval as skipped atomically."""
        resolved_at = datetime.now().astimezone().isoformat(timespec="microseconds")
        with self.connection() as connection:
            cursor = connection.execute(
                """
                UPDATE capture_intervals
                SET status = 'skipped', resolved_at = ?
                WHERE status = 'pending'
                """,
                (resolved_at,),
            )
        return int(cursor.rowcount)

    def create_activities(self, activities: Sequence[ActivityInput]) -> list[int]:
        if not activities:
            return []
        with self.connection() as connection:
            return self._insert_activities(connection, activities, interval_id=None)

    def create_activities_for_interval(
        self, interval_id: int, activities: Sequence[ActivityInput],
        excluded_minutes: float = 0.0,
    ) -> list[int]:
        if not activities:
            raise ValueError("At least one activity is required.")
        resolved_at = datetime.now().astimezone().isoformat(timespec="microseconds")
        with self.connection() as connection:
            interval = connection.execute(
                "SELECT status, start_time, end_time FROM capture_intervals WHERE id = ?",
                (interval_id,),
            ).fetchone()
            if interval is None:
                raise ValueError("Capture interval was not found.")
            if str(interval["status"]) != "pending":
                raise ValueError("The capture interval is no longer pending.")
            elapsed_minutes = (
                datetime.fromisoformat(interval["end_time"])
                - datetime.fromisoformat(interval["start_time"])
            ).total_seconds() / 60.0
            expected_worked = worked_minutes(elapsed_minutes, excluded_minutes)
            if excluded_minutes and abs(
                sum(item.duration_minutes for item in activities) - expected_worked
            ) > 0.005:
                raise ValueError("Allocated project minutes do not match worked minutes.")
            ids = self._insert_activities(connection, activities, interval_id=interval_id)
            connection.execute(
                """
                UPDATE capture_intervals
                SET status = 'logged', resolved_at = ?, excluded_minutes = ?
                WHERE id = ?
                """,
                (resolved_at, round(float(excluded_minutes), 4), interval_id),
            )
        return ids

    @staticmethod
    def _insert_activities(
        connection: sqlite3.Connection,
        activities: Sequence[ActivityInput],
        interval_id: int | None,
    ) -> list[int]:
        created_at = datetime.now().astimezone().isoformat(timespec="microseconds")
        ids: list[int] = []
        for activity in activities:
            if activity.source not in VALID_ACTIVITY_SOURCES:
                raise ValueError(f"Unknown activity source: {activity.source}")
            cursor = connection.execute(
                """
                INSERT INTO activities(
                    start_time, end_time, duration_minutes,
                    project, notes, created_at, interval_id, source, task
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    activity.start_time.astimezone().isoformat(timespec="seconds"),
                    activity.end_time.astimezone().isoformat(timespec="seconds"),
                    round(float(activity.duration_minutes), 4),
                    activity.project.strip(),
                    activity.notes.strip(),
                    created_at,
                    interval_id,
                    activity.source,
                    activity.task.strip(),
                ),
            )
            ids.append(int(cursor.lastrowid))
        return ids

    def update_activity_details(
        self, activity_id: int, project: str, task: str, notes: str
    ) -> None:
        """Correct the project, task and notes of one logged activity.

        Start time, end time and duration are deliberately immutable. An
        interval's activity rows must add up to its worked minutes, and manual
        rows were checked for overlaps when they were entered; editing a time in
        place could silently break either. A wrong time is fixed by deleting the
        entry (see :meth:`delete_activity`) and entering it again.
        """
        clean_project = project.strip()
        if not clean_project:
            raise ValueError("Project cannot be blank.")
        with self.connection() as connection:
            cursor = connection.execute(
                "UPDATE activities SET project = ?, task = ?, notes = ? WHERE id = ?",
                (clean_project, task.strip(), notes.strip(), activity_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("The activity was not found.")

    def delete_activity(self, activity_id: int) -> int:
        """Delete a logged activity and return how many rows were removed.

        A manual row (no ``interval_id``) is deleted on its own. A row that
        belongs to a capture interval takes every activity row of that interval
        with it, and the interval goes back to ``pending`` (``resolved_at`` and
        ``excluded_minutes`` cleared) so it can be logged again. That keeps
        "an interval's activity minutes equal its worked minutes" true: an
        interval is either fully logged or not logged at all.

        Everything happens in one transaction. An unknown id raises ValueError.
        """
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT interval_id FROM activities WHERE id = ?", (activity_id,)
            ).fetchone()
            if row is None:
                raise ValueError("The activity was not found.")
            interval_id = row["interval_id"]
            if interval_id is None:
                cursor = connection.execute(
                    "DELETE FROM activities WHERE id = ?", (activity_id,)
                )
                return int(cursor.rowcount)
            cursor = connection.execute(
                "DELETE FROM activities WHERE interval_id = ?", (interval_id,)
            )
            connection.execute(
                """
                UPDATE capture_intervals
                SET status = 'pending', resolved_at = NULL, excluded_minutes = 0
                WHERE id = ?
                """,
                (interval_id,),
            )
            return int(cursor.rowcount)

    def list_activities(
        self, start_date: date | None = None, end_date: date | None = None
    ) -> list[ActivityRecord]:
        query = (
            "SELECT a.*, COALESCE(ci.excluded_minutes, 0) AS interval_excluded_minutes "
            "FROM activities a LEFT JOIN capture_intervals ci ON a.interval_id = ci.id"
        )
        clauses: list[str] = []
        parameters: list[object] = []
        if start_date is not None:
            clauses.append("substr(a.start_time, 1, 10) >= ?")
            parameters.append(start_date.isoformat())
        if end_date is not None:
            clauses.append("substr(a.start_time, 1, 10) <= ?")
            parameters.append(end_date.isoformat())
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY a.start_time, a.id"
        with self.connection() as connection:
            rows = connection.execute(query, tuple(parameters)).fetchall()
        return [
            ActivityRecord(
                id=int(row["id"]),
                start_time=datetime.fromisoformat(str(row["start_time"])),
                end_time=datetime.fromisoformat(str(row["end_time"])),
                duration_minutes=float(row["duration_minutes"]),
                project=str(row["project"]),
                notes=str(row["notes"]),
                created_at=datetime.fromisoformat(str(row["created_at"])),
                interval_id=(
                    int(row["interval_id"])
                    if row["interval_id"] is not None
                    else None
                ),
                source=(
                    str(row["source"])
                    if "source" in row.keys() and row["source"]
                    else "automatic"
                ),
                task=(
                    str(row["task"])
                    if "task" in row.keys() and row["task"]
                    else ""
                ),
                interval_excluded_minutes=float(row["interval_excluded_minutes"]),
            )
            for row in rows
        ]

    def last_activity_end(self, on_date: date) -> datetime | None:
        """Return the latest end among activities that start on ``on_date``."""
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT end_time FROM activities WHERE substr(start_time, 1, 10) = ?",
                (on_date.isoformat(),),
            ).fetchall()
        # Compare parsed values: offsets can differ across a DST change, so
        # the text ordering is not reliable.
        ends = [datetime.fromisoformat(str(row["end_time"])) for row in rows]
        return max(ends, default=None)

    def note_history_by_project_task(
        self, activity_date: date
    ) -> dict[str, dict[str, list[str]]]:
        """Return unique same-day notes grouped by project and task.

        The empty-string task key represents projects/activities without a task.
        Notes are ordered most-recently-used first. Manual and automatic rows
        participate equally.
        """
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT project, COALESCE(task, '') AS task, notes, MAX(id) AS last_id
                FROM activities
                WHERE substr(start_time, 1, 10) = ?
                  AND TRIM(notes) <> ''
                GROUP BY project COLLATE NOCASE, task COLLATE NOCASE, notes
                ORDER BY project COLLATE NOCASE, task COLLATE NOCASE, last_id DESC
                """,
                (activity_date.isoformat(),),
            ).fetchall()

        history: dict[str, dict[str, list[str]]] = {}
        project_names: dict[str, str] = {}
        task_names: dict[tuple[str, str], str] = {}
        for row in rows:
            project = str(row["project"])
            task = str(row["task"] or "")
            project_key = project.casefold()
            canonical_project = project_names.setdefault(project_key, project)
            task_key = task.casefold()
            canonical_task = task_names.setdefault((project_key, task_key), task)
            history.setdefault(canonical_project, {}).setdefault(canonical_task, []).append(
                str(row["notes"])
            )
        return history

    def note_history_by_project(self, activity_date: date) -> dict[str, list[str]]:
        """Backward-compatible project-only view of same-day note history."""
        nested = self.note_history_by_project_task(activity_date)
        history: dict[str, list[str]] = {}
        for project, by_task in nested.items():
            seen: set[str] = set()
            notes: list[str] = []
            for task_notes in by_task.values():
                for note in task_notes:
                    key = note.casefold()
                    if key not in seen:
                        seen.add(key)
                        notes.append(note)
            history[project] = notes
        return history

    def last_activity_context(self) -> tuple[list[str], str]:
        """Return the project selection and notes from the most recent save."""
        with self.connection() as connection:
            row = connection.execute(
                "SELECT created_at, notes FROM activities ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return [], ""
            rows = connection.execute(
                """
                SELECT project FROM activities
                WHERE created_at = ?
                ORDER BY id
                """,
                (row["created_at"],),
            ).fetchall()
        return [str(item["project"]) for item in rows], str(row["notes"])

    def last_activity_projects(self) -> list[str]:
        projects, _notes = self.last_activity_context()
        return projects

    @staticmethod
    def week_bounds(reference_date: date) -> tuple[date, date]:
        """Return the Saturday and Friday of the work week containing reference_date.

        The work week runs Saturday through Friday (Saturday.weekday() == 5).
        """
        saturday = reference_date - timedelta(days=(reference_date.weekday() - 5) % 7)
        return saturday, saturday + timedelta(days=6)

    def current_week_daily_hours(
        self, reference_date: date | None = None
    ) -> dict[date, float]:
        """Return logged hours for each Saturday-Friday date in the current week."""
        day = reference_date or datetime.now().astimezone().date()
        saturday, friday = self.week_bounds(day)
        daily_hours = {saturday + timedelta(days=offset): 0.0 for offset in range(7)}

        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT substr(start_time, 1, 10) AS activity_date,
                       COALESCE(SUM(duration_minutes), 0) AS total_minutes
                FROM activities
                WHERE substr(start_time, 1, 10) >= ?
                  AND substr(start_time, 1, 10) <= ?
                GROUP BY substr(start_time, 1, 10)
                ORDER BY activity_date
                """,
                (saturday.isoformat(), friday.isoformat()),
            ).fetchall()

        for row in rows:
            activity_date = date.fromisoformat(str(row["activity_date"]))
            daily_hours[activity_date] = float(row["total_minutes"]) / 60.0
        return daily_hours

    def current_week_hours(self, reference_date: date | None = None) -> float:
        """Return logged hours for Saturday through Friday of the current week."""
        return sum(self.current_week_daily_hours(reference_date).values())

    def current_workweek_daily_hours(
        self, reference_date: date | None = None
    ) -> dict[date, float]:
        """Compatibility view: the Monday-Friday days of the Saturday-Friday week.

        Existing callers and tests pin this to Monday-Friday, so it stays that
        way; use current_week_daily_hours for the full Saturday-Friday week.
        """
        return {
            day: hours
            for day, hours in self.current_week_daily_hours(reference_date).items()
            if day.weekday() < 5
        }

    def current_workweek_hours(self, reference_date: date | None = None) -> float:
        """Compatibility view: logged hours for Monday through Friday of the week."""
        return sum(self.current_workweek_daily_hours(reference_date).values())

    def backup_to(self, destination: Path) -> Path:
        """Write a consistent copy of this database to destination."""
        return _backup_file(self.path, destination)

    @staticmethod
    def _interval_from_row(row: sqlite3.Row) -> CaptureIntervalRecord:
        resolved = row["resolved_at"]
        return CaptureIntervalRecord(
            id=int(row["id"]),
            start_time=datetime.fromisoformat(str(row["start_time"])),
            end_time=datetime.fromisoformat(str(row["end_time"])),
            status=str(row["status"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            resolved_at=datetime.fromisoformat(str(resolved)) if resolved else None,
            excluded_minutes=float(row["excluded_minutes"]),
        )


def quick_check_problem(path: Path) -> str | None:
    """Run ``PRAGMA quick_check`` and describe any damage; None when healthy.

    A file that is damaged or is not a SQLite database is reported as a
    problem. Operational errors (locked, unreadable, I/O) are raised instead,
    because restoring a backup would not fix them.
    """
    if not path.exists():
        raise FileNotFoundError(path)
    connection = sqlite3.connect(path, timeout=10)
    try:
        rows = connection.execute("PRAGMA quick_check").fetchall()
    except sqlite3.OperationalError:
        raise
    except sqlite3.DatabaseError as exc:
        return str(exc)
    finally:
        connection.close()
    messages = [str(row[0]) for row in rows]
    if messages == ["ok"]:
        return None
    return "; ".join(messages[:5]) or "quick_check returned no result"


def _backup_file(source: Path, destination: Path) -> Path:
    """Copy a live database with the SQLite backup API (safe with WAL)."""
    if not source.exists():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.unlink(missing_ok=True)
    try:
        source_connection = sqlite3.connect(source, timeout=10)
        try:
            target_connection = sqlite3.connect(temporary)
            try:
                source_connection.backup(target_connection)
                # Keep each backup a single self-contained file (no -wal/-shm).
                target_connection.execute("PRAGMA journal_mode = DELETE")
            finally:
                target_connection.close()
        finally:
            source_connection.close()
        # Replace only after a complete copy, so a failure never clobbers an
        # earlier good backup with the same name.
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def backup_file_name(day: date) -> str:
    return f"{BACKUP_PREFIX}{day.isoformat()}.db"


def list_backups(backup_dir: Path) -> list[Path]:
    """Return dated backups in backup_dir, newest first."""
    if not backup_dir.is_dir():
        return []
    dated: list[tuple[date, Path]] = []
    for candidate in backup_dir.iterdir():
        match = _BACKUP_NAME.match(candidate.name)
        if match is None or not candidate.is_file():
            continue
        try:
            day = date.fromisoformat(match.group(1))
        except ValueError:
            continue
        dated.append((day, candidate))
    return [path for _day, path in sorted(dated, reverse=True)]


def backup_database(
    db_path: Path,
    backup_dir: Path,
    keep: int = DEFAULT_BACKUP_KEEP,
    today: date | None = None,
    overwrite: bool = True,
) -> Path | None:
    """Write today's ``timecapture-YYYY-MM-DD.db`` backup and prune old ones.

    Returns the backup path, or None when there is no database to back up.
    With ``overwrite=False`` an existing backup for the same day is kept.
    Only the newest ``keep`` dated backups are retained.
    """
    if not db_path.exists():
        return None
    day = today or datetime.now().astimezone().date()
    destination = backup_dir / backup_file_name(day)
    if overwrite or not destination.exists():
        _backup_file(db_path, destination)
    for stale in list_backups(backup_dir)[max(1, keep):]:
        stale.unlink(missing_ok=True)
    return destination
