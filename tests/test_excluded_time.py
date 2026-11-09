"""Non-worked time regression tests without UI dependencies."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook

from timecapture.consolidation import ActivityConsolidator
from timecapture.database import DatabaseManager, SCHEMA_VERSION
from timecapture.exclusion import allocate_minutes, worked_minutes
from timecapture.exporter import ExcelExporter
from timecapture.models import ActivityInput


class ExclusionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.database = DatabaseManager(self.root / "capture.db")
        self.start = datetime(2026, 11, 9, 14, 0, tzinfo=timezone.utc)
        self.end = self.start + timedelta(minutes=30)

    def _make_interval(self, start, excluded, projects):
        end = start + timedelta(minutes=30)
        interval_id = self.database.create_capture_interval(start, end)
        share = allocate_minutes(30, excluded, len(projects))
        self.database.create_activities_for_interval(
            interval_id,
            [ActivityInput(start, end, share, project, note, task=task)
             for project, task, note in projects],
            excluded_minutes=excluded,
        )
        return interval_id

    def test_exclusion_calculation_and_validation(self):
        self.assertAlmostEqual(worked_minutes(30, 15), 15)
        self.assertAlmostEqual(allocate_minutes(30, 15, 2), 7.5)
        self.assertAlmostEqual(allocate_minutes(15, 0, 3), 5)
        for bad in (-1, 30, 31):
            with self.assertRaises(ValueError):
                worked_minutes(30, bad)
        with self.assertRaises(ValueError):
            allocate_minutes(30, 15, 0)

    def test_single_project_partial_exclusion_and_totals(self):
        interval_id = self._make_interval(
            self.start, 15, [("Project A", "Specifications", "Reviewed drawings")]
        )
        row = self.database.list_activities()[0]
        interval = self.database.list_capture_intervals()[0]
        self.assertEqual(row.interval_id, interval_id)
        self.assertAlmostEqual(row.duration_minutes, 15)
        self.assertAlmostEqual(row.interval_excluded_minutes, 15)
        self.assertAlmostEqual(interval.duration_minutes, 30)
        self.assertAlmostEqual(interval.excluded_minutes, 15)
        self.assertAlmostEqual(self.database.current_workweek_hours(self.start.date()), .25)

    def test_two_project_allocation_and_exclusion_is_interval_scoped(self):
        self._make_interval(self.start, 15, [
            ("Project A", "Specifications", "Review"),
            ("Project B", "Meetings", "Coordination"),
        ])
        rows = self.database.list_activities()
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(sum(row.duration_minutes for row in rows), 15)
        self.assertTrue(all(row.duration_minutes == 7.5 for row in rows))
        self.assertTrue(all(row.interval_excluded_minutes == 15 for row in rows))
        self.assertEqual(self.database.list_capture_intervals()[0].excluded_minutes, 15)

    def test_rejected_mismatch_is_atomic_and_does_not_complete_pending(self):
        interval_id = self.database.create_capture_interval(self.start, self.end)
        with self.assertRaises(ValueError):
            self.database.create_activities_for_interval(
                interval_id,
                [ActivityInput(self.start, self.end, 30, "Project A", "Bad")],
                excluded_minutes=15,
            )
        with self.assertRaises(ValueError):
            self.database.create_activities_for_interval(
                interval_id,
                [ActivityInput(self.start, self.end, 0, "Project A", "Bad")],
                excluded_minutes=30,
            )
        self.assertEqual(len(self.database.list_activities()), 0)
        self.assertEqual(self.database.pending_interval_count(), 1)
        self.assertAlmostEqual(self.database.list_capture_intervals()[0].excluded_minutes, 0)

    def test_export_shows_reduced_hours_and_audit_exclusion(self):
        self._make_interval(self.start, 15, [
            ("Project A", "Specifications", "Review"),
        ])
        path = self.root / "week.xlsx"
        ExcelExporter(self.database, path).export(
            self.start.date(), self.start.date(), path, include_summary=True
        )
        book = load_workbook(path, data_only=True)
        try:
            raw = book["Raw Data"]
            self.assertEqual(raw.cell(2, 6).value, .25)
            self.assertEqual(raw.cell(2, 9).value, 15)
            self.assertEqual(raw.cell(1, 9).value, "Interval Excluded (min)")
            rows = list(book["Consolidated Summary"].values)
            self.assertTrue(any("15 min excluded" in str(cell)
                                for row in rows for cell in row))
            self.assertTrue(any("0.25 hr" in str(cell)
                                for row in rows for cell in row))
        finally:
            book.close()

    def test_adjacent_normal_and_partial_ranges_are_not_falsely_merged(self):
        self._make_interval(self.start, 0, [("Project A", "", "Review")])
        self._make_interval(self.end, 15, [("Project A", "", "Review")])
        entries = ActivityConsolidator(self.database).consolidate(
            self.start.date(), self.start.date()
        )
        self.assertEqual(len(entries), 1)
        self.assertAlmostEqual(entries[0].hours, .75)
        self.assertEqual(len(entries[0].ranges), 2)
        self.assertAlmostEqual(entries[0].ranges[1].excluded_minutes, 15)
        text = ActivityConsolidator.format_detailed_summary(entries)
        self.assertIn("15 min excluded", text)

    def test_old_schema_migrates_preserving_activity_and_zero_exclusion(self):
        path = self.root / "legacy_v4.db"
        con = sqlite3.connect(path)
        con.executescript("""
            CREATE TABLE activities (id INTEGER PRIMARY KEY, start_time TEXT NOT NULL,
            end_time TEXT NOT NULL, duration_minutes REAL NOT NULL,
            project TEXT NOT NULL, notes TEXT NOT NULL, created_at TEXT NOT NULL,
            interval_id INTEGER, source TEXT NOT NULL DEFAULT 'automatic',
            task TEXT NOT NULL DEFAULT '');
            CREATE TABLE capture_intervals (id INTEGER PRIMARY KEY,
            start_time TEXT NOT NULL, end_time TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL, resolved_at TEXT);
            PRAGMA user_version = 4;
        """)
        for sql in [
            "INSERT INTO capture_intervals(id,start_time,end_time,status,created_at) VALUES (1,?,?, 'logged', ?)",
        ]:
            con.execute(sql,(self.start.isoformat(),self.end.isoformat(),self.start.isoformat()))
        con.execute("INSERT INTO activities(start_time,end_time,duration_minutes,project,notes,created_at,interval_id) VALUES(?,?,30,'Project A','Legacy',?,1)",
                    (self.start.isoformat(),self.end.isoformat(),self.start.isoformat()))
        con.commit(); con.close()
        upgraded = DatabaseManager(path)
        self.assertEqual(upgraded.list_activities()[0].notes, 'Legacy')
        self.assertEqual(upgraded.list_capture_intervals()[0].excluded_minutes, 0.0)
        with upgraded.connection() as check:
            self.assertEqual(check.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
