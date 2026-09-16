from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook

from timecapture.database import DatabaseManager
from timecapture.exporter import ExcelExporter
from timecapture.models import ActivityInput


class ExportRangeTests(unittest.TestCase):
    def test_filtered_export_includes_only_selected_dates(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            today = datetime.now().astimezone().replace(
                hour=9, minute=0, second=0, microsecond=0
            )
            old = today - timedelta(days=10)
            database.create_activities(
                [
                    ActivityInput(old, old + timedelta(minutes=30), 30, "Old", ""),
                    ActivityInput(today, today + timedelta(minutes=30), 30, "Current", ""),
                ]
            )
            exporter = ExcelExporter(
                database, root / "Exports" / "TimeCaptureLog.xlsx"
            )
            destination = exporter.filtered_export_path(today.date(), today.date())
            exporter.export(today.date(), today.date(), destination)

            workbook = load_workbook(destination, data_only=True)
            try:
                sheet = workbook.active
                self.assertEqual(sheet.max_row, 2)
                self.assertEqual(sheet["D2"].value, "Current")
            finally:
                workbook.close()

    def test_filtered_filename_is_descriptive(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            exporter = ExcelExporter(
                DatabaseManager(root / "test.db"),
                root / "Exports" / "TimeCaptureLog.xlsx",
            )
            start = datetime(2026, 8, 1).date()
            end = datetime(2026, 8, 5).date()
            self.assertEqual(
                exporter.filtered_export_path(start, end).name,
                "TimeCapture_2026-08-01_to_2026-08-05.xlsx",
            )


if __name__ == "__main__":
    unittest.main()
