from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from timecapture.database import DatabaseManager, SCHEMA_VERSION
from timecapture.models import ActivityInput


class DatabaseV11Tests(unittest.TestCase):
    def test_old_database_migrates_without_losing_activities(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "legacy.db"
            connection = sqlite3.connect(path)
            connection.executescript(
                """
                CREATE TABLE activities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    duration_minutes REAL NOT NULL,
                    project TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                PRAGMA user_version = 1;
                """
            )
            now = datetime.now().astimezone()
            connection.execute(
                """
                INSERT INTO activities(
                    start_time, end_time, duration_minutes, project, notes, created_at
                ) VALUES (?, ?, 30, 'Legacy Project', 'Preserve me', ?)
                """,
                (
                    now.isoformat(timespec="seconds"),
                    (now + timedelta(minutes=30)).isoformat(timespec="seconds"),
                    now.isoformat(timespec="seconds"),
                ),
            )
            connection.commit()
            connection.close()

            database = DatabaseManager(path)

            self.assertEqual(len(database.list_activities()), 1)
            with database.connection() as migrated:
                version = migrated.execute("PRAGMA user_version").fetchone()[0]
                columns = {
                    row[1]
                    for row in migrated.execute("PRAGMA table_info(activities)").fetchall()
                }
            self.assertEqual(version, SCHEMA_VERSION)
            self.assertIn("interval_id", columns)

    def test_pending_interval_can_be_logged_or_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            start = datetime.now().astimezone().replace(microsecond=0)
            end = start + timedelta(minutes=30)
            interval_id = database.create_capture_interval(start, end)
            self.assertEqual(database.pending_interval_count(), 1)

            database.create_activities_for_interval(
                interval_id,
                [ActivityInput(start, end, 30, "Project A", "Logged")],
            )
            self.assertEqual(database.pending_interval_count(), 0)
            self.assertEqual(database.list_capture_intervals()[0].status, "logged")
            self.assertEqual(database.list_activities()[0].interval_id, interval_id)

            second_id = database.create_capture_interval(
                end, end + timedelta(minutes=30)
            )
            database.skip_capture_interval(second_id)
            self.assertEqual(database.list_capture_intervals()[-1].status, "skipped")

    def test_skip_all_pending_intervals_preserves_logged_activity(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            start = datetime.now().astimezone().replace(microsecond=0)
            first = database.create_capture_interval(start, start + timedelta(minutes=30))
            second = database.create_capture_interval(
                start + timedelta(minutes=30), start + timedelta(minutes=60)
            )
            third = database.create_capture_interval(
                start + timedelta(minutes=60), start + timedelta(minutes=90)
            )
            database.create_activities_for_interval(
                first,
                [
                    ActivityInput(
                        start,
                        start + timedelta(minutes=30),
                        30,
                        "Project A",
                        "Keep this activity",
                    )
                ],
            )

            skipped = database.skip_all_pending_intervals()

            self.assertEqual(skipped, 2)
            self.assertEqual(database.pending_interval_count(), 0)
            statuses = [item.status for item in database.list_capture_intervals()]
            self.assertEqual(statuses, ["logged", "skipped", "skipped"])
            activities = database.list_activities()
            self.assertEqual(len(activities), 1)
            self.assertEqual(activities[0].interval_id, first)
            self.assertEqual(activities[0].notes, "Keep this activity")
            self.assertNotEqual(second, third)


if __name__ == "__main__":
    unittest.main()
