from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook

from timecapture.database import DatabaseManager
from timecapture.exporter import ExcelExporter
from timecapture.models import ActivityInput


class WeeklyExportTests(unittest.TestCase):
    def test_workweek_range_is_monday_through_friday(self) -> None:
        monday, friday = ExcelExporter.workweek_range(date(2026, 8, 14))
        self.assertEqual(monday, date(2026, 8, 10))
        self.assertEqual(friday, date(2026, 8, 14))

    def test_weekly_export_uses_predictable_filename_and_filters_dates(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            exporter = ExcelExporter(
                database, root / "OneDrive Folder" / "TimeCaptureLog.xlsx"
            )

            prior_friday = datetime(2026, 8, 7, 9, 0, tzinfo=timezone.utc)
            monday = datetime(2026, 8, 10, 9, 0, tzinfo=timezone.utc)
            friday = datetime(2026, 8, 14, 16, 0, tzinfo=timezone.utc)
            database.create_activities(
                [
                    ActivityInput(
                        prior_friday,
                        prior_friday + timedelta(minutes=30),
                        30,
                        "Prior Week",
                        "",
                    ),
                    ActivityInput(
                        monday, monday + timedelta(minutes=30), 30, "Monday", ""
                    ),
                    ActivityInput(
                        friday, friday + timedelta(minutes=30), 30, "Friday", ""
                    ),
                ]
            )

            # Friday 2026-08-14 belongs to the Saturday 08-08 .. Friday 08-14 week.
            path = exporter.export_workweek(date(2026, 8, 14))
            self.assertEqual(
                path.name,
                "TimeCapture_Week_2026-08-08_to_2026-08-14.xlsx",
            )
            self.assertEqual(path.parent, root / "OneDrive Folder")

            workbook = load_workbook(path, data_only=True)
            try:
                self.assertEqual(workbook.sheetnames, ["Consolidated Summary", "Raw Data"])
                sheet = workbook["Raw Data"]
                projects = [sheet.cell(row=row, column=4).value for row in range(2, sheet.max_row + 1)]
                self.assertEqual(projects, ["Monday", "Friday"])
            finally:
                workbook.close()

    def test_weekly_export_regenerates_same_file_instead_of_numbering_copies(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            exporter = ExcelExporter(
                database, root / "Exports" / "TimeCaptureLog.xlsx"
            )
            start = datetime(2026, 8, 10, 9, 0, tzinfo=timezone.utc)
            database.create_activities(
                [ActivityInput(start, start + timedelta(minutes=30), 30, "First", "")]
            )
            first_path = exporter.export_workweek(date(2026, 8, 14))

            later = datetime(2026, 8, 11, 9, 0, tzinfo=timezone.utc)
            database.create_activities(
                [ActivityInput(later, later + timedelta(minutes=30), 30, "Second", "")]
            )
            second_path = exporter.export_workweek(date(2026, 8, 14))

            self.assertEqual(first_path, second_path)
            self.assertEqual(
                len(list((root / "Exports").glob("TimeCapture_Week_*.xlsx"))), 1
            )
            workbook = load_workbook(second_path, data_only=True)
            try:
                self.assertEqual(workbook["Raw Data"].max_row, 3)
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
