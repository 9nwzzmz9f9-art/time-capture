from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook

from timecapture.database import DatabaseManager
from timecapture.exporter import ExcelExporter
from timecapture.models import ActivityInput


class ExportSummaryTests(unittest.TestCase):
    def test_summary_export_preserves_raw_blank_note_and_adds_summary_sheets(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            tz = timezone.utc
            start = datetime(2026, 9, 21, 8, 0, tzinfo=tz)

            first = database.create_capture_interval(start, start + timedelta(minutes=30))
            database.create_activities_for_interval(
                first,
                [
                    ActivityInput(
                        start,
                        start + timedelta(minutes=30),
                        30,
                        "Project Alpha",
                        "Reviewed specifications",
                    )
                ],
            )
            second_start = start + timedelta(minutes=30)
            second = database.create_capture_interval(
                second_start, second_start + timedelta(minutes=30)
            )
            database.create_activities_for_interval(
                second,
                [
                    ActivityInput(
                        second_start,
                        second_start + timedelta(minutes=30),
                        30,
                        "Project Alpha",
                        "",
                    )
                ],
            )

            output = root / "Exports" / "week.xlsx"
            ExcelExporter(database, output).export(
                start.date(), start.date(), output, include_summary=True
            )
            workbook = load_workbook(output, data_only=True)
            try:
                self.assertEqual(
                    workbook.sheetnames,
                    ["Time Capture Log", "Daily Summary", "Detailed Summary"],
                )
                raw = workbook["Time Capture Log"]
                self.assertEqual(raw["F2"].value, "Reviewed specifications")
                self.assertIn(raw["F3"].value, (None, ""))

                daily = workbook["Daily Summary"]
                rows = list(daily.iter_rows(min_row=2, values_only=True))
                self.assertTrue(
                    any(
                        row[2] == "Project Alpha"
                        and row[4] == "Reviewed specifications"
                        and abs(float(row[5]) - 1.0) < 1e-6
                        for row in rows
                    )
                )

                detailed = workbook["Detailed Summary"]
                values = [row for row in detailed.iter_rows(min_row=2, values_only=True)]
                expected_range = f"{start.astimezone().strftime("%I:%M %p").lstrip("0")}–{(start + timedelta(minutes=60)).astimezone().strftime("%I:%M %p").lstrip("0")}"
                self.assertTrue(any(expected_range in str(row[5]) for row in values))
            finally:
                workbook.close()

    def test_master_export_remains_raw_only_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            start = datetime.now().astimezone()
            database.create_activities(
                [ActivityInput(start, start + timedelta(minutes=30), 30, "Project A", "Note")]
            )
            output = root / "TimeCaptureLog.xlsx"
            ExcelExporter(database, output).export()
            workbook = load_workbook(output, data_only=True)
            try:
                self.assertEqual(workbook.sheetnames, ["Time Capture Log"])
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
