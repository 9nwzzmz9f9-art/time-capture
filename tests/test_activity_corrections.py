"""Editing and deleting logged activities (DatabaseManager, no Qt)."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from timecapture.database import DatabaseManager
from timecapture.models import ActivityInput

MONDAY = date(2026, 12, 7)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(MONDAY.year, MONDAY.month, MONDAY.day, hour, minute).astimezone()


class ActivityCorrectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = DatabaseManager(Path(self.folder.name) / "test.db")

    def _log_interval(self, start: datetime, end: datetime, projects: list[str]) -> int:
        """Log a capture interval split evenly across projects; return its id."""
        interval_id = self.database.create_capture_interval(start, end)
        minutes = (end - start).total_seconds() / 60.0 / len(projects)
        self.database.create_activities_for_interval(
            interval_id,
            [
                ActivityInput(start, end, minutes, project, notes=f"{project} note")
                for project in projects
            ],
        )
        return interval_id

    def _manual(self, start: datetime, end: datetime, project: str) -> int:
        minutes = (end - start).total_seconds() / 60.0
        return self.database.create_activities(
            [ActivityInput(start, end, minutes, project, "typed", source="manual")]
        )[0]

    def _interval_row(self, interval_id: int) -> sqlite3.Row:
        with self.database.connection() as connection:
            return connection.execute(
                "SELECT * FROM capture_intervals WHERE id = ?", (interval_id,)
            ).fetchone()

    # --- update_activity_details -----------------------------------------

    def test_update_changes_project_task_and_notes(self) -> None:
        activity_id = self._manual(at(9), at(10), "Alpha")
        self.database.update_activity_details(activity_id, "  Beta ", " Design ", " fixed ")
        (record,) = self.database.list_activities()
        self.assertEqual(
            (record.project, record.task, record.notes), ("Beta", "Design", "fixed")
        )

    def test_update_leaves_times_and_duration_untouched(self) -> None:
        self._log_interval(at(9), at(9, 30), ["Alpha", "Beta"])
        before = self.database.list_activities()
        self.database.update_activity_details(before[0].id, "Gamma", "", "")
        after = self.database.list_activities()
        for old, new in zip(before, after):
            self.assertEqual(
                (old.start_time, old.end_time, old.duration_minutes, old.interval_id),
                (new.start_time, new.end_time, new.duration_minutes, new.interval_id),
            )
        self.assertEqual([item.project for item in after], ["Gamma", "Beta"])

    def test_update_rejects_unknown_id(self) -> None:
        with self.assertRaises(ValueError):
            self.database.update_activity_details(999, "Alpha", "", "")

    def test_update_rejects_blank_project(self) -> None:
        activity_id = self._manual(at(9), at(10), "Alpha")
        with self.assertRaises(ValueError):
            self.database.update_activity_details(activity_id, "   ", "", "")
        self.assertEqual(self.database.list_activities()[0].project, "Alpha")

    # --- delete_activity ---------------------------------------------------

    def test_delete_manual_row_deletes_only_that_row(self) -> None:
        first = self._manual(at(9), at(10), "Alpha")
        second = self._manual(at(10), at(11), "Beta")
        self._log_interval(at(11), at(11, 30), ["Gamma"])
        self.assertEqual(self.database.delete_activity(first), 1)
        remaining = self.database.list_activities()
        self.assertEqual([item.project for item in remaining], ["Beta", "Gamma"])
        self.assertEqual(remaining[0].id, second)
        self.assertEqual(self.database.pending_interval_count(), 0)

    def test_delete_interval_row_deletes_siblings_and_reopens_interval(self) -> None:
        interval_id = self.database.create_capture_interval(at(9), at(10))
        self.database.create_activities_for_interval(
            interval_id,
            [
                ActivityInput(at(9), at(10), 25.0, "Alpha"),
                ActivityInput(at(9), at(10), 25.0, "Beta"),
            ],
            excluded_minutes=10.0,
        )
        other = self._log_interval(at(10), at(10, 30), ["Gamma"])
        self.assertEqual(self._interval_row(interval_id)["excluded_minutes"], 10.0)
        pending_before = self.database.pending_interval_count()

        beta_id = self.database.list_activities()[1].id
        self.assertEqual(self.database.delete_activity(beta_id), 2)

        self.assertEqual(
            [item.project for item in self.database.list_activities()], ["Gamma"]
        )
        row = self._interval_row(interval_id)
        self.assertEqual(row["status"], "pending")
        self.assertIsNone(row["resolved_at"])
        self.assertEqual(row["excluded_minutes"], 0)
        self.assertEqual(self.database.pending_interval_count(), pending_before + 1)
        self.assertEqual(self.database.oldest_pending_interval().id, interval_id)
        # The other interval is untouched.
        self.assertEqual(self._interval_row(other)["status"], "logged")

    def test_reopened_interval_can_be_logged_again(self) -> None:
        interval_id = self._log_interval(at(9), at(9, 30), ["Alpha"])
        self.database.delete_activity(self.database.list_activities()[0].id)
        self.database.create_activities_for_interval(
            interval_id, [ActivityInput(at(9), at(9, 30), 30.0, "Beta")]
        )
        (record,) = self.database.list_activities()
        self.assertEqual((record.project, record.interval_id), ("Beta", interval_id))

    def test_delete_unknown_id_raises(self) -> None:
        self._manual(at(9), at(10), "Alpha")
        with self.assertRaises(ValueError):
            self.database.delete_activity(999)
        self.assertEqual(len(self.database.list_activities()), 1)

    def test_delete_twice_raises_the_second_time(self) -> None:
        activity_id = self._manual(at(9), at(10), "Alpha")
        self.database.delete_activity(activity_id)
        with self.assertRaises(ValueError):
            self.database.delete_activity(activity_id)

    def test_weekly_total_drops_by_removed_minutes(self) -> None:
        self._manual(at(8), at(9), "Alpha")
        self._log_interval(at(9), at(9, 30), ["Alpha", "Beta"])
        self.assertAlmostEqual(self.database.current_week_hours(MONDAY), 1.5)
        sibling = self.database.list_activities()[1]
        self.assertIsNotNone(sibling.interval_id)
        self.database.delete_activity(sibling.id)
        # Both 15-minute halves of the 30-minute interval are gone.
        self.assertAlmostEqual(self.database.current_week_hours(MONDAY), 1.0)
        self.assertAlmostEqual(
            self.database.current_week_daily_hours(MONDAY)[MONDAY], 1.0
        )


if __name__ == "__main__":
    unittest.main()
