from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from timecapture.database import DatabaseManager
from timecapture.models import ActivityInput


class DatabaseManagerTests(unittest.TestCase):
    def test_activity_batch_and_last_projects(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            start = datetime.now().astimezone()
            end = start + timedelta(minutes=30)
            database.create_activities(
                [
                    ActivityInput(start, end, 15, "Project A", "Shared work"),
                    ActivityInput(start, end, 15, "Project B", "Shared work"),
                ]
            )
            records = database.list_activities()
            self.assertEqual(len(records), 2)
            self.assertAlmostEqual(sum(item.duration_minutes for item in records), 30)
            self.assertEqual(database.last_activity_projects(), ["Project A", "Project B"])

    def test_projects_are_case_insensitive(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            database.upsert_project("Project Alpha")
            database.upsert_project("project alpha")
            self.assertEqual(len(database.list_projects()), 1)


if __name__ == "__main__":
    unittest.main()
