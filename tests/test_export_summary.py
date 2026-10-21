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
    def test_summary_export_is_consolidated_summary_plus_raw_data(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            start = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)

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
                [ActivityInput(second_start, second_start + timedelta(minutes=30), 30, "Project Alpha", "")],
            )
            third_start = start + timedelta(hours=2)
            third = database.create_capture_interval(
                third_start, third_start + timedelta(minutes=30)
            )
            database.create_activities_for_interval(
                third,
                [
                    ActivityInput(
                        third_start,
                        third_start + timedelta(minutes=30),
                        30,
                        "Project Alpha",
                        "Reviewed specifications",
                    )
                ],
            )

            output = root / "Exports" / "week.xlsx"
            ExcelExporter(database, output).export(
                start.date(), start.date(), output, include_summary=True
            )
            workbook = load_workbook(output, data_only=True)
            try:
                self.assertEqual(workbook.sheetnames, ["Consolidated Summary", "Raw Data"])

                raw = workbook["Raw Data"]
                self.assertEqual(
                    [cell.value for cell in raw[1]],
                    ["Date", "Start", "End", "Project", "Task", "Hours", "Notes", "Source"],
                )
                self.assertIn(raw["E2"].value, (None, ""))
                self.assertEqual(raw["G2"].value, "Reviewed specifications")
                self.assertIn(raw["G3"].value, (None, ""))
                self.assertEqual(raw["H2"].value, "automatic")

                summary = workbook["Consolidated Summary"]
                rows = list(summary.iter_rows(values_only=True))
                local_start = start.astimezone()
                local_end = (start + timedelta(hours=1)).astimezone()
                later_start = (start + timedelta(hours=2)).astimezone()
                later_end = (start + timedelta(hours=2, minutes=30)).astimezone()
                expected_ranges = (
                    f"{local_start.strftime('%I:%M %p').lstrip('0')}–"
                    f"{local_end.strftime('%I:%M %p').lstrip('0')}, "
                    f"{later_start.strftime('%I:%M %p').lstrip('0')}–"
                    f"{later_end.strftime('%I:%M %p').lstrip('0')}"
                )
                self.assertTrue(
                    any(
                        row[0] == "Project Alpha"
                        and row[2] == "Reviewed specifications"
                        and row[3] == expected_ranges
                        and abs(float(row[4]) - 1.5) < 1e-6
                        for row in rows
                        if row[4] is not None
                    )
                )
                self.assertTrue(
                    any(
                        row[0] == "Project Alpha Total"
                        and abs(float(row[4]) - 1.5) < 1e-6
                        for row in rows
                        if row[4] is not None
                    )
                )
                self.assertTrue(
                    any(
                        isinstance(row[0], str)
                        and "Monday" in row[0]
                        and "1.50 hr" in row[0]
                        for row in rows
                    )
                )
                self.assertAlmostEqual(float(summary["E2"].value), 1.5)
            finally:
                workbook.close()

    def test_consolidated_summary_includes_day_and_project_totals(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            start = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)
            database.create_activities(
                [
                    ActivityInput(start, start + timedelta(minutes=30), 30, "Project A", "Review"),
                    ActivityInput(
                        start + timedelta(minutes=30),
                        start + timedelta(hours=1),
                        30,
                        "Project A",
                        "Coordination",
                    ),
                    ActivityInput(
                        start + timedelta(hours=1),
                        start + timedelta(hours=2),
                        60,
                        "Project B",
                        "Design",
                    ),
                ]
            )
            output = root / "summary.xlsx"
            ExcelExporter(database, output).export(
                start.date(), start.date(), output, include_summary=True
            )
            workbook = load_workbook(output, data_only=True)
            try:
                rows = list(
                    workbook["Consolidated Summary"].iter_rows(values_only=True)
                )
                totals = {
                    row[0]: float(row[4])
                    for row in rows
                    if isinstance(row[0], str)
                    and row[0].endswith(" Total")
                    and row[4] is not None
                }
                self.assertAlmostEqual(totals["Project A Total"], 1.0)
                self.assertAlmostEqual(totals["Project B Total"], 1.0)
                self.assertAlmostEqual(
                    float(workbook["Consolidated Summary"]["E2"].value), 2.0
                )
                self.assertAlmostEqual(sum(totals.values()), 2.0)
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
                self.assertEqual(workbook.sheetnames, ["Raw Data"])
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
