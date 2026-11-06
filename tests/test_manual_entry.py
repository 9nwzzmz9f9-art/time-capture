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
from timecapture.timeline import FixedIntervalTimeline


class ManualEntryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = DatabaseManager(self.root / "timecapture.db")
        self.manual = ManualEntryManager(self.database)
        self.tz = timezone.utc
        self.start = datetime(2026, 9, 23, 8, 0, tzinfo=self.tz)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_creates_simple_manual_entry(self) -> None:
        ids = self.manual.create_entry(
            self.start,
            self.start + timedelta(hours=1),
            ["Project A"],
            {"Project A": "Reviewed utility specifications"},
        )

        self.assertEqual(len(ids), 1)
        activity = self.database.list_activities()[0]
        self.assertEqual(activity.project, "Project A")
        self.assertEqual(activity.notes, "Reviewed utility specifications")
        self.assertAlmostEqual(activity.duration_minutes, 60.0)
        self.assertEqual(activity.source, "manual")
        self.assertIsNone(activity.interval_id)

    def test_multi_project_manual_entry_splits_time_and_preserves_notes(self) -> None:
        self.manual.create_entry(
            self.start,
            self.start + timedelta(hours=1),
            ["Project A", "Project B"],
            {"Project A": "Specifications", "Project B": "Design review"},
        )

        activities = self.database.list_activities()
        self.assertEqual(len(activities), 2)
        by_project = {item.project: item for item in activities}
        self.assertAlmostEqual(by_project["Project A"].duration_minutes, 30.0)
        self.assertAlmostEqual(by_project["Project B"].duration_minutes, 30.0)
        self.assertEqual(by_project["Project A"].notes, "Specifications")
        self.assertEqual(by_project["Project B"].notes, "Design review")
        self.assertTrue(all(item.source == "manual" for item in activities))

    def test_manual_entries_are_in_weekly_totals(self) -> None:
        self.manual.create_entry(
            self.start,
            self.start + timedelta(hours=1, minutes=30),
            ["Project A"],
            {"Project A": "Backfill"},
        )

        daily = self.database.current_workweek_daily_hours(self.start.date())
        self.assertAlmostEqual(daily[self.start.date()], 1.5)
        self.assertAlmostEqual(self.database.current_workweek_hours(self.start.date()), 1.5)

    def test_manual_entry_appears_in_raw_and_summary_export(self) -> None:
        self.manual.create_entry(
            self.start,
            self.start + timedelta(hours=1),
            ["Project A"],
            {"Project A": "Backfilled review"},
        )
        destination = self.root / "manual.xlsx"
        exporter = ExcelExporter(self.database, destination)
        exporter.export(
            self.start.date(), self.start.date(), destination, include_summary=True
        )

        workbook = load_workbook(destination, data_only=True)
        try:
            self.assertEqual(
                workbook.sheetnames,
                ["Consolidated Summary", "Raw Data"],
            )
            raw_rows = list(workbook["Raw Data"].iter_rows(values_only=True))
            self.assertTrue(
                any(
                    row[3] == "Project A"
                    and abs(float(row[5]) - 1.0) < 0.0001
                    and row[6] == "Backfilled review"
                    for row in raw_rows[1:]
                )
            )
            self.assertTrue(
                any(
                    row[3] == "Project A"
                    and abs(float(row[5]) - 1.0) < 0.0001
                    and row[6] == "Backfilled review"
                    and row[7] == "manual"
                    for row in raw_rows[1:]
                )
            )
            summary_rows = list(
                workbook["Consolidated Summary"].iter_rows(values_only=True)
            )
            self.assertTrue(
                any(
                    row[0] == "Project A"
                    and abs(float(row[2]) - 1.0) < 0.0001
                    for row in summary_rows
                    if row[2] is not None
                )
            )
            self.assertTrue(
                any(
                    row[0] is None
                    and row[1] is None
                    and abs(float(row[2]) - 1.0) < 0.0001
                    and row[3] == "Backfilled review"
                    for row in summary_rows
                    if row[2] is not None
                )
            )
        finally:
            workbook.close()

    def test_overlap_detection_finds_logged_and_pending_time(self) -> None:
        self.manual.create_entry(
            self.start,
            self.start + timedelta(minutes=30),
            ["Project A"],
            {"Project A": "Existing"},
        )
        pending_start = self.start + timedelta(minutes=30)
        self.database.create_capture_interval(
            pending_start, pending_start + timedelta(minutes=30)
        )

        overlaps = self.manual.find_overlaps(
            self.start + timedelta(minutes=15),
            self.start + timedelta(minutes=45),
        )

        self.assertEqual({item.kind for item in overlaps}, {"logged", "pending"})
        self.assertEqual(len(overlaps), 2)

    def test_manual_entry_does_not_shift_fixed_schedule(self) -> None:
        timeline = FixedIntervalTimeline(30)
        automatic_start = self.start + timedelta(hours=1)
        timeline.start(automatic_start)
        original_boundary = timeline.next_boundary

        self.manual.create_entry(
            self.start,
            automatic_start,
            ["Project A"],
            {"Project A": "Backfill"},
        )

        self.assertEqual(timeline.next_boundary, original_boundary)
        closed = timeline.close_due(automatic_start + timedelta(minutes=30))
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0].start_time, automatic_start)
        self.assertEqual(closed[0].end_time, automatic_start + timedelta(minutes=30))

    def test_manual_and_automatic_entries_consolidate_together(self) -> None:
        self.manual.create_entry(
            self.start,
            self.start + timedelta(hours=1),
            ["Project A"],
            {"Project A": "Reviewed specifications"},
        )
        automatic_start = self.start + timedelta(hours=1)
        automatic_end = automatic_start + timedelta(minutes=30)
        interval_id = self.database.create_capture_interval(
            automatic_start, automatic_end
        )
        self.database.create_activities_for_interval(
            interval_id,
            [
                ActivityInput(
                    automatic_start,
                    automatic_end,
                    30,
                    "Project A",
                    "Reviewed specifications",
                )
            ],
        )

        engine = ActivityConsolidator(self.database)
        entries = engine.consolidate(self.start.date(), self.start.date())
        entry = next(
            item
            for item in entries
            if item.project == "Project A"
            and item.note == "Reviewed specifications"
        )
        self.assertAlmostEqual(entry.hours, 1.5)
        self.assertEqual(len(entry.ranges), 1)
        self.assertEqual(entry.ranges[0].start_time, self.start)
        self.assertEqual(entry.ranges[0].end_time, automatic_end)

        resolved = engine.resolved_activities(self.start.date(), self.start.date())
        self.assertEqual({item.source for item in resolved}, {"manual", "automatic"})

    def test_manual_entry_can_supply_immediately_preceding_blank_note_context(self) -> None:
        self.manual.create_entry(
            self.start,
            self.start + timedelta(hours=1),
            ["Project A"],
            {"Project A": "Reviewed specifications"},
        )
        automatic_start = self.start + timedelta(hours=1)
        automatic_end = automatic_start + timedelta(minutes=30)
        interval_id = self.database.create_capture_interval(
            automatic_start, automatic_end
        )
        self.database.create_activities_for_interval(
            interval_id,
            [ActivityInput(automatic_start, automatic_end, 30, "Project A", "")],
        )

        resolved = ActivityConsolidator(self.database).resolved_activities(
            self.start.date(), self.start.date()
        )
        self.assertEqual(resolved[-1].effective_note, "Reviewed specifications")

    def test_v2_database_migrates_source_without_losing_existing_activity(self) -> None:
        legacy_path = self.root / "v2.db"
        connection = sqlite3.connect(legacy_path)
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
                interval_id INTEGER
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
            PRAGMA user_version = 2;
            """
        )
        connection.execute(
            """
            INSERT INTO activities(
                start_time, end_time, duration_minutes, project, notes,
                created_at, interval_id
            ) VALUES (?, ?, 30, 'Existing Project', 'Preserve me', ?, NULL)
            """,
            (
                self.start.isoformat(timespec="seconds"),
                (self.start + timedelta(minutes=30)).isoformat(timespec="seconds"),
                self.start.isoformat(timespec="seconds"),
            ),
        )
        connection.commit()
        connection.close()

        migrated = DatabaseManager(legacy_path)
        activities = migrated.list_activities()
        self.assertEqual(len(activities), 1)
        self.assertEqual(activities[0].notes, "Preserve me")
        self.assertEqual(activities[0].source, "automatic")
        with migrated.connection() as check:
            version = check.execute("PRAGMA user_version").fetchone()[0]
            columns = {
                row[1] for row in check.execute("PRAGMA table_info(activities)").fetchall()
            }
        self.assertEqual(version, SCHEMA_VERSION)
        self.assertIn("source", columns)
        self.assertIn("task", columns)
        self.assertEqual(activities[0].task, "")


if __name__ == "__main__":
    unittest.main()
