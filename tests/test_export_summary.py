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

                # Raw Data is intentionally unchanged by v1.7.2.
                raw = workbook["Raw Data"]
                self.assertEqual(
                    [cell.value for cell in raw[1]],
                    ["Date", "Start", "End", "Project", "Task", "Hours", "Notes", "Source", "Interval Excluded (min)"],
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

                # New order: Project, Task, Hours, Note, Time Ranges.
                self.assertIn(
                    ("Project", "Task", "Hours", "Note", "Time Ranges"),
                    rows,
                )
                self.assertTrue(
                    any(
                        row[0] == "Project Alpha"
                        and abs(float(row[2]) - 1.5) < 1e-6
                        and row[3] is None
                        for row in rows
                        if row[2] is not None
                    )
                )
                self.assertTrue(
                    any(
                        row[0] is None
                        and row[1] is None
                        and abs(float(row[2]) - 1.5) < 1e-6
                        and row[3] == "Reviewed specifications"
                        and row[4] == expected_ranges
                        for row in rows
                        if row[2] is not None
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
                self.assertAlmostEqual(float(summary["C2"].value), 1.5)
            finally:
                workbook.close()

    def test_consolidated_summary_uses_project_and_task_header_totals(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = DatabaseManager(root / "timecapture.db")
            start = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)
            database.create_activities(
                [
                    ActivityInput(
                        start,
                        start + timedelta(minutes=30),
                        30,
                        "Project A",
                        "Review",
                        task="Design",
                    ),
                    ActivityInput(
                        start + timedelta(minutes=30),
                        start + timedelta(hours=1),
                        30,
                        "Project A",
                        "Coordination",
                        task="Design",
                    ),
                    ActivityInput(
                        start + timedelta(hours=1),
                        start + timedelta(hours=2),
                        60,
                        "Project A",
                        "Client call",
                        task="PM",
                    ),
                    ActivityInput(
                        start + timedelta(hours=2),
                        start + timedelta(hours=3),
                        60,
                        "Project B",
                        "Field review",
                    ),
                ]
            )
            output = root / "summary.xlsx"
            ExcelExporter(database, output).export(
                start.date(), start.date(), output, include_summary=True
            )
            workbook = load_workbook(output, data_only=True)
            try:
                summary = workbook["Consolidated Summary"]
                rows = list(summary.iter_rows(values_only=True))

                # Project headers contain project daily totals in the Hours column.
                project_totals = {
                    row[0]: float(row[2])
                    for row in rows
                    if row[0] in {"Project A", "Project B"} and row[2] is not None
                }
                self.assertAlmostEqual(project_totals["Project A"], 2.0)
                self.assertAlmostEqual(project_totals["Project B"], 1.0)

                # Named tasks get their own subtotal/header rows.
                task_totals = {
                    row[1]: float(row[2])
                    for row in rows
                    if row[1] in {"Design", "PM"} and row[2] is not None
                }
                self.assertAlmostEqual(task_totals["Design"], 1.0)
                self.assertAlmostEqual(task_totals["PM"], 1.0)

                # Project names are not repeated on note detail rows.
                self.assertTrue(
                    any(
                        row[0] is None
                        and row[1] is None
                        and row[3] == "Review"
                        and abs(float(row[2]) - 0.5) < 1e-6
                        for row in rows
                        if row[2] is not None
                    )
                )
                self.assertAlmostEqual(float(summary["C2"].value), 3.0)
                self.assertAlmostEqual(sum(project_totals.values()), 3.0)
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
