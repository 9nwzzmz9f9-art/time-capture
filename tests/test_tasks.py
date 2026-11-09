from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook

from timecapture.consolidation import ActivityConsolidator
from timecapture.database import DatabaseManager, SCHEMA_VERSION
from timecapture.exporter import ExcelExporter
from timecapture.manual_entry import ManualEntryManager
from timecapture.models import ActivityInput
from timecapture.projects import ProjectManager


class TaskFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = DatabaseManager(self.root / "timecapture.db")
        self.start = datetime(2026, 10, 19, 8, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_project_workbook_reads_project_specific_tasks_and_deduplicates(self) -> None:
        manager = ProjectManager(self.root / "ProjectList.xlsx", self.database)
        manager.ensure_workbook()
        workbook = load_workbook(manager.workbook_path)
        try:
            projects = workbook["Projects"]
            projects.append(["Project A"])
            projects.append(["Project B"])
            tasks = workbook["Tasks"]
            tasks.append(["Project A", "Task 1"])
            tasks.append(["Project A", "Task 2"])
            tasks.append(["project a", "task 1"])
            tasks.append(["Project B", "Design"])
            workbook.save(manager.workbook_path)
        finally:
            workbook.close()

        mapping = manager.read_tasks()
        self.assertEqual(mapping["Project A"], ["Task 1", "Task 2"])
        self.assertEqual(mapping["Project B"], ["Design"])


    def test_ensure_tasks_sheet_upgrades_existing_project_workbook(self) -> None:
        path = self.root / "ProjectList.xlsx"
        manager = ProjectManager(path, self.database)
        manager.ensure_workbook()
        workbook = load_workbook(path)
        try:
            del workbook["Tasks"]
            workbook.save(path)
        finally:
            workbook.close()
        self.assertTrue(manager.ensure_tasks_sheet())
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            self.assertIn("Tasks", workbook.sheetnames)
            self.assertEqual(workbook["Tasks"]["A1"].value, "Project")
            self.assertEqual(workbook["Tasks"]["B1"].value, "Task")
        finally:
            workbook.close()

    def test_existing_workbook_without_tasks_sheet_remains_valid(self) -> None:
        path = self.root / "ProjectList.xlsx"
        manager = ProjectManager(path, self.database)
        manager.ensure_workbook()
        workbook = load_workbook(path)
        try:
            del workbook["Tasks"]
            workbook.save(path)
        finally:
            workbook.close()
        self.assertEqual(manager.read_tasks(), {})

    def test_activity_task_is_stored_and_same_day_history_is_task_specific(self) -> None:
        self.database.create_activities(
            [
                ActivityInput(
                    self.start,
                    self.start + timedelta(minutes=30),
                    30,
                    "Project A",
                    "Reviewed specs",
                    task="Specifications",
                ),
                ActivityInput(
                    self.start + timedelta(minutes=30),
                    self.start + timedelta(minutes=60),
                    30,
                    "Project A",
                    "Client call",
                    task="Project Management",
                ),
            ]
        )
        records = self.database.list_activities()
        self.assertEqual(records[0].task, "Specifications")
        history = self.database.note_history_by_project_task(self.start.date())
        self.assertEqual(history["Project A"]["Specifications"], ["Reviewed specs"])
        self.assertEqual(history["Project A"]["Project Management"], ["Client call"])

    def test_blank_note_continuation_requires_same_project_and_task(self) -> None:
        first_end = self.start + timedelta(minutes=30)
        first = self.database.create_capture_interval(self.start, first_end)
        self.database.create_activities_for_interval(
            first,
            [
                ActivityInput(
                    self.start,
                    first_end,
                    30,
                    "Project A",
                    "Reviewed specs",
                    task="Specifications",
                )
            ],
        )

        second_end = first_end + timedelta(minutes=30)
        second = self.database.create_capture_interval(first_end, second_end)
        self.database.create_activities_for_interval(
            second,
            [
                ActivityInput(
                    first_end,
                    second_end,
                    30,
                    "Project A",
                    "",
                    task="Specifications",
                )
            ],
        )

        third_end = second_end + timedelta(minutes=30)
        third = self.database.create_capture_interval(second_end, third_end)
        self.database.create_activities_for_interval(
            third,
            [
                ActivityInput(
                    second_end,
                    third_end,
                    30,
                    "Project A",
                    "",
                    task="Project Management",
                )
            ],
        )

        resolved = ActivityConsolidator(self.database).resolved_activities(
            self.start.date(), self.start.date()
        )
        self.assertEqual(resolved[1].effective_note, "Reviewed specs")
        self.assertEqual(resolved[2].effective_note, "")

    def test_manual_entry_preserves_task_and_consolidates_with_automatic(self) -> None:
        manual = ManualEntryManager(self.database)
        manual.create_entry(
            self.start,
            self.start + timedelta(minutes=30),
            ["Project A"],
            {"Project A": "Reviewed specs"},
            {"Project A": "Specifications"},
        )
        auto_start = self.start + timedelta(minutes=30)
        auto_end = auto_start + timedelta(minutes=30)
        interval = self.database.create_capture_interval(auto_start, auto_end)
        self.database.create_activities_for_interval(
            interval,
            [
                ActivityInput(
                    auto_start,
                    auto_end,
                    30,
                    "Project A",
                    "Reviewed specs",
                    task="Specifications",
                )
            ],
        )
        entries = ActivityConsolidator(self.database).consolidate(
            self.start.date(), self.start.date()
        )
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].task, "Specifications")
        self.assertAlmostEqual(entries[0].hours, 1.0)
        self.assertEqual(len(entries[0].ranges), 1)

    def test_export_includes_task_column_and_task_subtotal(self) -> None:
        self.database.create_activities(
            [
                ActivityInput(
                    self.start,
                    self.start + timedelta(minutes=30),
                    30,
                    "Project A",
                    "Reviewed specs",
                    task="Specifications",
                ),
                ActivityInput(
                    self.start + timedelta(minutes=30),
                    self.start + timedelta(minutes=60),
                    30,
                    "Project A",
                    "Drawing review",
                    task="Specifications",
                ),
            ]
        )
        output = self.root / "week.xlsx"
        ExcelExporter(self.database, output).export(
            self.start.date(), self.start.date(), output, include_summary=True
        )
        workbook = load_workbook(output, data_only=True)
        try:
            raw = workbook["Raw Data"]
            self.assertEqual(
                [cell.value for cell in raw[1]],
                ["Date", "Start", "End", "Project", "Task", "Hours", "Notes", "Source", "Interval Excluded (min)"],
            )
            self.assertEqual(raw["E2"].value, "Specifications")
            rows = list(workbook["Consolidated Summary"].iter_rows(values_only=True))
            self.assertTrue(
                any(
                    row[0] == "Project A"
                    and abs(float(row[2]) - 1.0) < 1e-6
                    for row in rows
                    if row[2] is not None
                )
            )
            self.assertTrue(
                any(
                    row[1] == "Specifications"
                    and abs(float(row[2]) - 1.0) < 1e-6
                    for row in rows
                    if row[2] is not None
                )
            )
            self.assertTrue(
                any(
                    row[0] is None
                    and row[1] is None
                    and row[3] == "Reviewed specs"
                    and abs(float(row[2]) - 0.5) < 1e-6
                    for row in rows
                    if row[2] is not None
                )
            )
        finally:
            workbook.close()

    def test_v3_database_migrates_task_column_without_losing_data(self) -> None:
        path = self.root / "v3.db"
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
                created_at TEXT NOT NULL,
                interval_id INTEGER,
                source TEXT NOT NULL DEFAULT 'automatic'
            );
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE capture_intervals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                UNIQUE(start_time, end_time)
            );
            PRAGMA user_version = 3;
            """
        )
        connection.execute(
            """
            INSERT INTO activities(
                start_time, end_time, duration_minutes, project, notes,
                created_at, interval_id, source
            ) VALUES (?, ?, 30, 'Existing Project', 'Keep me', ?, NULL, 'automatic')
            """,
            (
                self.start.isoformat(timespec="seconds"),
                (self.start + timedelta(minutes=30)).isoformat(timespec="seconds"),
                self.start.isoformat(timespec="seconds"),
            ),
        )
        connection.commit()
        connection.close()

        migrated = DatabaseManager(path)
        record = migrated.list_activities()[0]
        self.assertEqual(record.notes, "Keep me")
        self.assertEqual(record.task, "")
        with migrated.connection() as check:
            version = check.execute("PRAGMA user_version").fetchone()[0]
            columns = {
                row[1] for row in check.execute("PRAGMA table_info(activities)").fetchall()
            }
        self.assertEqual(version, SCHEMA_VERSION)
        self.assertIn("task", columns)


if __name__ == "__main__":
    unittest.main()
