from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from timecapture.database import DatabaseManager
from timecapture.manual_entry import ManualEntryManager
from timecapture.models import ActivityInput


class NoteHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.database = DatabaseManager(Path(self.temp.name) / "timecapture.db")
        self.manual = ManualEntryManager(self.database)
        self.start = datetime(2026, 9, 27, 8, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_history_is_project_specific_deduplicated_and_same_day_only(self) -> None:
        rows = [
            ("Project A", "Reviewed utility specifications"),
            ("Project A", "Reviewed utility specifications"),
            ("Project A", "Reviewed contractor drawings"),
            ("Project B", "Design review"),
            ("Project A", ""),
        ]
        for index, (project, note) in enumerate(rows):
            start = self.start + timedelta(minutes=30 * index)
            self.database.create_activities(
                [ActivityInput(start, start + timedelta(minutes=30), 30, project, note)]
            )

        next_day = self.start + timedelta(days=1)
        self.database.create_activities(
            [
                ActivityInput(
                    next_day,
                    next_day + timedelta(minutes=30),
                    30,
                    "Project A",
                    "Tomorrow note",
                )
            ]
        )

        history = self.database.note_history_by_project(self.start.date())
        self.assertEqual(
            history["Project A"],
            ["Reviewed contractor drawings", "Reviewed utility specifications"],
        )
        self.assertEqual(history["Project B"], ["Design review"])
        self.assertNotIn("Tomorrow note", history["Project A"])
        self.assertNotIn("", history["Project A"])

    def test_manual_entries_are_in_same_day_note_history(self) -> None:
        self.manual.create_entry(
            self.start,
            self.start + timedelta(minutes=30),
            ["Project A"],
            {"Project A": "Backfilled note"},
        )
        history = self.database.note_history_by_project(self.start.date())
        self.assertEqual(history["Project A"], ["Backfilled note"])

    def test_new_and_blank_notes_remain_valid_values(self) -> None:
        self.database.create_activities(
            [
                ActivityInput(
                    self.start,
                    self.start + timedelta(minutes=30),
                    30,
                    "Project A",
                    "A completely new note",
                ),
                ActivityInput(
                    self.start + timedelta(minutes=30),
                    self.start + timedelta(minutes=60),
                    30,
                    "Project A",
                    "",
                ),
            ]
        )
        activities = self.database.list_activities()
        self.assertEqual(activities[0].notes, "A completely new note")
        self.assertEqual(activities[1].notes, "")


if __name__ == "__main__":
    unittest.main()
