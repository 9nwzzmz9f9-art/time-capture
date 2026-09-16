from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from timecapture.database import DatabaseManager
from timecapture.projects import ProjectManager


class ProjectManagerTests(unittest.TestCase):
    def test_add_project_updates_workbook_and_database(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            manager = ProjectManager(root / "ProjectList.xlsx", database)
            manager.ensure_workbook()
            manager.add_project("  Project   Beta  ")
            manager.add_project("project beta")
            self.assertEqual(manager.read_projects(), ["Project Beta"])
            self.assertEqual(database.list_projects(), ["Project Beta"])


if __name__ == "__main__":
    unittest.main()
