"""Weekly totals and the weekly export cover the Saturday-Friday work week."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openpyxl import load_workbook

from timecapture.database import DatabaseManager
from timecapture.exporter import ExcelExporter, week_to_auto_export
from timecapture.models import ActivityInput


TZ = timezone(timedelta(hours=-4))
SATURDAY = date(2026, 8, 15)
SUNDAY = date(2026, 8, 16)
MONDAY = date(2026, 8, 17)
WEDNESDAY = date(2026, 8, 19)
FRIDAY = date(2026, 8, 21)
NEXT_SATURDAY = date(2026, 8, 22)


class WeekBoundsTests(unittest.TestCase):
    def test_any_day_maps_to_the_same_saturday_and_friday(self) -> None:
        for day in (SATURDAY, SUNDAY, WEDNESDAY, FRIDAY):
            with self.subTest(day=day):
                self.assertEqual(DatabaseManager.week_bounds(day), (SATURDAY, FRIDAY))

    def test_following_saturday_starts_a_new_week(self) -> None:
        self.assertEqual(
            DatabaseManager.week_bounds(NEXT_SATURDAY),
            (NEXT_SATURDAY, NEXT_SATURDAY + timedelta(days=6)),
        )
        self.assertEqual(
            DatabaseManager.week_bounds(SATURDAY - timedelta(days=1)),
            (SATURDAY - timedelta(days=7), SATURDAY - timedelta(days=1)),
        )


class AutoExportWeekTests(unittest.TestCase):
    def test_friday_exports_the_week_ending_that_day(self) -> None:
        self.assertEqual(week_to_auto_export(FRIDAY), SATURDAY)

    def test_saturday_and_sunday_catch_up_on_the_week_just_finished(self) -> None:
        self.assertEqual(week_to_auto_export(NEXT_SATURDAY), SATURDAY)
        self.assertEqual(week_to_auto_export(NEXT_SATURDAY + timedelta(days=1)), SATURDAY)

    def test_monday_through_thursday_do_not_export(self) -> None:
        for offset in range(4):
            day = MONDAY + timedelta(days=offset)
            with self.subTest(day=day):
                self.assertIsNone(week_to_auto_export(day))


class FullWeekTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.database = DatabaseManager(self.root / "timecapture.db")

    def _add(self, day: date, hours: float, project: str) -> None:
        start = datetime(day.year, day.month, day.day, 9, 0, tzinfo=TZ)
        self.database.create_activities(
            [ActivityInput(start, start + timedelta(hours=hours), hours * 60, project, "")]
        )

    def _seed(self) -> None:
        self._add(SATURDAY - timedelta(days=1), 8.0, "Previous Friday")
        self._add(SATURDAY, 2.0, "Saturday Work")
        self._add(SUNDAY, 1.5, "Sunday Work")
        self._add(MONDAY, 8.0, "Monday Work")
        self._add(FRIDAY, 6.0, "Friday Work")
        self._add(NEXT_SATURDAY, 3.0, "Next Saturday")

    def test_current_week_daily_hours_starts_on_saturday(self) -> None:
        self._seed()
        daily = self.database.current_week_daily_hours(WEDNESDAY)
        self.assertEqual(list(daily), [SATURDAY + timedelta(days=i) for i in range(7)])
        self.assertEqual(next(iter(daily)).weekday(), 5)
        self.assertAlmostEqual(daily[SATURDAY], 2.0)
        self.assertAlmostEqual(daily[SUNDAY], 1.5)
        self.assertAlmostEqual(daily[FRIDAY], 6.0)

    def test_saturday_and_friday_share_a_week_and_next_saturday_does_not(self) -> None:
        self._seed()
        # 2.0 Sat + 1.5 Sun + 8.0 Mon + 6.0 Fri; previous Friday and next Saturday excluded.
        for day in (SATURDAY, FRIDAY):
            with self.subTest(day=day):
                self.assertAlmostEqual(self.database.current_week_hours(day), 17.5)
        self.assertAlmostEqual(self.database.current_week_hours(NEXT_SATURDAY), 3.0)

    def test_workweek_compat_views_are_monday_through_friday_of_the_week(self) -> None:
        self._seed()
        daily = self.database.current_workweek_daily_hours(SUNDAY)
        self.assertEqual(list(daily), [MONDAY + timedelta(days=i) for i in range(5)])
        self.assertAlmostEqual(self.database.current_workweek_hours(SUNDAY), 14.0)

    def test_weekly_export_covers_saturday_through_friday(self) -> None:
        self._seed()
        exporter = ExcelExporter(self.database, self.root / "Exports" / "TimeCaptureLog.xlsx")

        path = exporter.export_week(WEDNESDAY)

        self.assertEqual(path.name, "TimeCapture_Week_2026-08-15_to_2026-08-21.xlsx")
        self.assertEqual(exporter.week_export_path(SATURDAY).name, path.name)
        workbook = load_workbook(path, data_only=True)
        try:
            self.assertEqual(workbook.sheetnames, ["Consolidated Summary", "Raw Data"])
            raw = workbook["Raw Data"]
            projects = [raw.cell(row, 4).value for row in range(2, raw.max_row + 1)]
            self.assertEqual(
                projects, ["Saturday Work", "Sunday Work", "Monday Work", "Friday Work"]
            )

            summary = workbook["Consolidated Summary"]
            self.assertAlmostEqual(float(summary["C2"].value), 17.5)
            self.assertEqual(
                summary["A3"].value,
                "Week of Sat Aug 15, 2026 – Fri Aug 21, 2026 (Saturday–Friday)",
            )
            day_headers = [
                row[0]
                for row in summary.iter_rows(values_only=True)
                if isinstance(row[0], str) and " hr" in row[0]
            ]
            self.assertTrue(any(text.startswith("Saturday") for text in day_headers))
            self.assertTrue(any(text.startswith("Friday") for text in day_headers))
        finally:
            workbook.close()

    def test_export_workweek_alias_covers_the_same_saturday_friday_week(self) -> None:
        self._seed()
        exporter = ExcelExporter(self.database, self.root / "Exports" / "TimeCaptureLog.xlsx")
        path = exporter.export_workweek(MONDAY)
        self.assertEqual(path.name, "TimeCapture_Week_2026-08-15_to_2026-08-21.xlsx")
        workbook = load_workbook(path, data_only=True)
        try:
            raw = workbook["Raw Data"]
            projects = {raw.cell(row, 4).value for row in range(2, raw.max_row + 1)}
            self.assertIn("Saturday Work", projects)
            self.assertNotIn("Next Saturday", projects)
        finally:
            workbook.close()


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class EndDayWeeklyExportTests(unittest.TestCase):
    """_finish_day triggers the weekly export for the right Saturday-Friday week."""

    def setUp(self) -> None:
        from timecapture.controller import TimeCaptureController

        self.cls = TimeCaptureController
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = DatabaseManager(Path(self.folder.name) / "test.db")

    def _end_day_on(self, day: date) -> MagicMock:
        ctl = SimpleNamespace(
            state="idle",
            database=self.database,
            config=SimpleNamespace(get=lambda key, default=None: True),
            logger=MagicMock(),
            scheduler=MagicMock(),
            _prompt_timer=MagicMock(),
            _displayed_interval_id=None,
            _persist_session_state=MagicMock(),
            _close_reminder=MagicMock(),
            _notify=MagicMock(),
            _update_ui=MagicMock(),
            export_now=MagicMock(return_value=True),
            _export_week_for_start=MagicMock(return_value=True),
            _clear_deferred_weekly_export=MagicMock(),
            _mark_deferred_weekly_export=MagicMock(),
        )
        ended_at = datetime(day.year, day.month, day.day, 17, 0).astimezone()
        with patch("timecapture.controller.datetime") as fake_datetime:
            fake_datetime.now.return_value = ended_at
            self.cls._finish_day(ctl, queue_current_partial=True)
        return ctl._export_week_for_start

    def test_friday_end_day_exports_saturday_to_friday(self) -> None:
        export = self._end_day_on(FRIDAY)
        export.assert_called_once_with(SATURDAY, silent=True)

    def test_weekend_end_day_catches_up_on_previous_week(self) -> None:
        for day in (NEXT_SATURDAY, NEXT_SATURDAY + timedelta(days=1)):
            with self.subTest(day=day):
                export = self._end_day_on(day)
                export.assert_called_once_with(SATURDAY, silent=True)

    def test_midweek_end_day_does_not_export(self) -> None:
        self._end_day_on(WEDNESDAY).assert_not_called()


if __name__ == "__main__":
    unittest.main()
