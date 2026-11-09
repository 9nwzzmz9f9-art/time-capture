from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook

from timecapture.database import DatabaseManager
from timecapture.exporter import ExcelExporter
from timecapture.models import ActivityInput


class ExcelExporterTests(unittest.TestCase):
    def test_export_contains_expected_columns_and_hours(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            start = datetime.now().astimezone()
            database.create_activities(
                [
                    ActivityInput(
                        start,
                        start + timedelta(minutes=30),
                        30,
                        "Project Gamma",
                        "Reviewed field plan",
                    )
                ]
            )
            export_path = root / "Exports" / "TimeCaptureLog.xlsx"
            ExcelExporter(database, export_path).export()
            workbook = load_workbook(export_path, data_only=True)
            try:
                sheet = workbook.active
                self.assertEqual(
                    [cell.value for cell in sheet[1]],
                    ["Date", "Start", "End", "Project", "Task", "Hours", "Notes", "Source", "Interval Excluded (min)"],
                )
                self.assertEqual(sheet["D2"].value, "Project Gamma")
                self.assertEqual(sheet["E2"].value, None)
                self.assertAlmostEqual(sheet["F2"].value, 0.5)
                self.assertEqual(sheet["H2"].value, "automatic")
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
