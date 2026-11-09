from __future__ import annotations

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


SCHEMA_VERSION = 5
VALID_INTERVAL_STATUSES = {"pending", "logged", "skipped"}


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
        start_text = start_time.astimezone().isoformat(timespec="seconds")
        end_text = end_time.astimezone().isoformat(timespec="seconds")
        created_at = datetime.now().astimezone().isoformat(timespec="microseconds")
        with self.connection() as connection:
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

    def current_workweek_daily_hours(
        self, reference_date: date | None = None
    ) -> dict[date, float]:
        """Return logged hours for each Monday-Friday date in the current workweek."""
        day = reference_date or datetime.now().astimezone().date()
        monday = day - timedelta(days=day.weekday())
        friday = monday + timedelta(days=4)
        daily_hours = {monday + timedelta(days=offset): 0.0 for offset in range(5)}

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
                (monday.isoformat(), friday.isoformat()),
            ).fetchall()

        for row in rows:
            activity_date = date.fromisoformat(str(row["activity_date"]))
            daily_hours[activity_date] = float(row["total_minutes"]) / 60.0
        return daily_hours

    def current_workweek_hours(self, reference_date: date | None = None) -> float:
        """Return logged hours for Monday through Friday of the current workweek."""
        return sum(self.current_workweek_daily_hours(reference_date).values())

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
