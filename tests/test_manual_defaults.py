from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from unittest import mock

from timecapture.database import DatabaseManager
from timecapture.manual_defaults import default_times, last_hour_times, start_of_day_times
from timecapture.models import ActivityInput


PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QDate, QTime
    from PySide6.QtWidgets import QApplication

    from timecapture.ui.manual_entry_dialog import ManualEntryDialog


TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 9, 23, 14, 30, tzinfo=TZ)
TODAY = NOW.date()
PAST = date(2026, 9, 21)


class DefaultTimesTests(unittest.TestCase):
    def test_continues_from_same_day_last_end(self) -> None:
        last_end = datetime(2026, 9, 21, 16, 0, tzinfo=TZ)
        start, end = default_times(PAST, NOW, last_end)
        self.assertEqual(start, datetime(2026, 9, 21, 16, 0, tzinfo=TZ))
        self.assertEqual(end, datetime(2026, 9, 21, 17, 0, tzinfo=TZ))

    def test_today_continues_from_last_end_when_block_fits(self) -> None:
        last_end = datetime(2026, 9, 23, 12, 0, tzinfo=TZ)
        self.assertEqual(
            default_times(TODAY, NOW, last_end),
            (last_end, last_end + timedelta(hours=1)),
        )

    def test_today_clamps_end_to_now(self) -> None:
        last_end = datetime(2026, 9, 23, 14, 0, tzinfo=TZ)
        self.assertEqual(default_times(TODAY, NOW, last_end), (last_end, NOW))

    def _today_at(self, hour: int, minute: int) -> datetime:
        return datetime(2026, 9, 23, hour, minute, tzinfo=TZ)

    def test_today_without_entries_starts_at_workday_start(self) -> None:
        self.assertEqual(
            default_times(TODAY, NOW, None),
            (self._today_at(9, 0), self._today_at(10, 0)),
        )

    def test_today_without_entries_early_in_workday_ends_now(self) -> None:
        now = self._today_at(9, 20)
        self.assertEqual(default_times(TODAY, now, None), (self._today_at(9, 0), now))

    def test_today_without_entries_before_workday_is_block_ending_now(self) -> None:
        now = self._today_at(8, 0)
        self.assertEqual(default_times(TODAY, now, None), (self._today_at(7, 0), now))

    def test_today_without_entries_exactly_at_workday_start(self) -> None:
        now = self._today_at(9, 0)
        start, end = default_times(TODAY, now, None)
        self.assertLess(start, end)
        self.assertEqual((start, end), (self._today_at(8, 0), now))

    def test_custom_workday_start_for_today(self) -> None:
        workday = time(7, 30)
        self.assertEqual(
            default_times(TODAY, NOW, None, workday_start=workday),
            (self._today_at(7, 30), self._today_at(8, 30)),
        )
        now = self._today_at(7, 45)
        self.assertEqual(
            default_times(TODAY, now, None, workday_start=workday),
            (self._today_at(7, 30), now),
        )
        now = self._today_at(7, 0)
        self.assertEqual(
            default_times(TODAY, now, None, workday_start=workday),
            (self._today_at(6, 0), now),
        )

    def test_custom_workday_start_for_past_date(self) -> None:
        start, end = default_times(PAST, NOW, None, workday_start=time(7, 30))
        self.assertEqual(
            (start, end),
            (datetime(2026, 9, 21, 7, 30, tzinfo=TZ), datetime(2026, 9, 21, 8, 30, tzinfo=TZ)),
        )

    def test_today_without_entries_stays_on_date_and_not_in_future(self) -> None:
        for hour, minute in ((0, 0), (0, 5), (8, 55), (9, 0), (9, 5), (12, 0), (23, 55)):
            now = self._today_at(hour, minute)
            start, end = default_times(TODAY, now, None)
            self.assertLess(start, end, now)
            self.assertEqual((start.date(), end.date()), (TODAY, TODAY), now)
            if now.time() != time(0, 0):
                self.assertLessEqual(end, now, now)

    def test_past_date_without_entries_starts_at_workday_start(self) -> None:
        start, end = default_times(PAST, NOW, None)
        self.assertEqual(start, datetime(2026, 9, 21, 9, 0, tzinfo=TZ))
        self.assertEqual(end, datetime(2026, 9, 21, 10, 0, tzinfo=TZ))

    def test_custom_workday_start_and_block(self) -> None:
        start, end = default_times(
            PAST, NOW, None, workday_start=time(7, 30), block=timedelta(minutes=30)
        )
        self.assertEqual((start.time(), end.time()), (time(7, 30), time(8, 0)))

    def test_last_end_on_another_date_is_ignored(self) -> None:
        last_end = datetime(2026, 9, 20, 16, 0, tzinfo=TZ)
        start, _end = default_times(PAST, NOW, last_end)
        self.assertEqual(start.time(), time(9, 0))

    def test_last_end_at_or_after_now_falls_back_to_block_ending_now(self) -> None:
        for last_end in (NOW, NOW + timedelta(minutes=20)):
            start, end = default_times(TODAY, NOW, last_end)
            self.assertLess(start, end)
            self.assertEqual((start, end), (NOW - timedelta(hours=1), NOW))

    def test_today_just_after_midnight_stays_on_selected_date(self) -> None:
        now = datetime(2026, 9, 23, 0, 20, tzinfo=TZ)
        start, end = default_times(TODAY, now, None)
        self.assertEqual((start.date(), start.time(), end), (TODAY, time(0, 0), now))
        start, end = default_times(TODAY, now.replace(minute=0), None)
        self.assertLess(start, end)

    def test_late_last_end_does_not_cross_midnight(self) -> None:
        last_end = datetime(2026, 9, 21, 23, 30, tzinfo=TZ)
        start, end = default_times(PAST, NOW, last_end)
        self.assertEqual((start, end.date(), end.time()), (last_end, PAST, time(23, 59)))

    def test_results_are_aware_when_now_is_aware(self) -> None:
        for last_end in (None, datetime(2026, 9, 21, 16, 0, tzinfo=TZ)):
            for selected in (TODAY, PAST):
                start, end = default_times(selected, NOW, last_end)
                self.assertIsNotNone(start.tzinfo)
                self.assertIsNotNone(end.tzinfo)
                self.assertLess(start, end)

    def test_mixed_naive_and_aware_inputs_do_not_raise(self) -> None:
        naive_now = NOW.replace(tzinfo=None)
        aware_last = datetime(2026, 9, 23, 14, 0, tzinfo=timezone.utc)
        start, end = default_times(TODAY, naive_now, aware_last)
        self.assertIsNone(start.tzinfo)
        self.assertEqual((start.time(), end), (time(14, 0), naive_now))

        naive_last = datetime(2026, 9, 23, 14, 0)
        start, end = default_times(TODAY, NOW, naive_last)
        self.assertIsNotNone(start.tzinfo)
        self.assertEqual((start.time(), end), (time(14, 0), NOW))


class PresetTimesTests(unittest.TestCase):
    def test_start_of_day_past_date(self) -> None:
        self.assertEqual(
            start_of_day_times(PAST, NOW),
            (datetime(2026, 9, 21, 9, 0, tzinfo=TZ), datetime(2026, 9, 21, 10, 0, tzinfo=TZ)),
        )

    def test_start_of_day_today_clamps_to_now(self) -> None:
        now = datetime(2026, 9, 23, 9, 20, tzinfo=TZ)
        start, end = start_of_day_times(TODAY, now, time(9, 0))
        self.assertEqual((start.time(), end), (time(9, 0), now))

    def test_start_of_day_today_before_workday_keeps_full_block(self) -> None:
        now = datetime(2026, 9, 23, 8, 0, tzinfo=TZ)
        start, end = start_of_day_times(TODAY, now, time(9, 0))
        self.assertEqual((start.time(), end.time()), (time(9, 0), time(10, 0)))

    def test_last_hour(self) -> None:
        self.assertEqual(last_hour_times(NOW), (NOW - timedelta(hours=1), NOW))

    def test_last_hour_does_not_cross_midnight(self) -> None:
        now = datetime(2026, 9, 23, 0, 20, tzinfo=TZ)
        start, end = last_hour_times(now)
        self.assertEqual((start, end), (datetime(2026, 9, 23, 0, 0, tzinfo=TZ), now))


class LastActivityEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.database = DatabaseManager(Path(self.temp.name) / "test.db")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _add(self, start: datetime, minutes: int) -> None:
        self.database.create_activities(
            [ActivityInput(start, start + timedelta(minutes=minutes), minutes, "Project A")]
        )

    def test_returns_latest_end_for_date_and_ignores_other_dates(self) -> None:
        local = datetime(2026, 9, 21, 9, 0).astimezone()
        self._add(local, 60)
        self._add(local.replace(hour=13), 180)  # ends 16:00
        self._add(local.replace(hour=11), 30)
        self._add(local + timedelta(days=1), 600)  # next day, ends later
        self._add(local - timedelta(days=1, hours=-10), 120)  # previous day

        result = self.database.last_activity_end(date(2026, 9, 21))
        self.assertEqual(result, local.replace(hour=16))
        self.assertIsNotNone(result.tzinfo)

    def test_returns_none_for_date_with_nothing(self) -> None:
        self._add(datetime(2026, 9, 21, 9, 0).astimezone(), 60)
        self.assertIsNone(self.database.last_activity_end(date(2026, 9, 22)))


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class ManualEntryDialogDefaultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.local_now = datetime(2026, 9, 23, 14, 30).astimezone()
        patcher = mock.patch(
            "timecapture.ui.manual_entry_dialog._now", return_value=self.local_now
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.last_ends = {
            date(2026, 9, 23): datetime(2026, 9, 23, 11, 15).astimezone(),
            date(2026, 9, 21): datetime(2026, 9, 21, 16, 0).astimezone(),
        }

    def _dialog(self) -> "ManualEntryDialog":
        dialog = ManualEntryDialog(["Project A"], last_end_provider=self.last_ends.get)
        self.addCleanup(dialog.close)
        return dialog

    def _times(self, dialog) -> tuple[QTime, QTime]:
        return dialog.start_edit.time(), dialog.end_edit.time()

    def test_opens_continuing_from_todays_last_end(self) -> None:
        dialog = self._dialog()
        self.assertEqual(dialog.date_edit.date(), QDate(2026, 9, 23))
        self.assertEqual(self._times(dialog), (QTime(11, 15), QTime(12, 15)))

    def test_without_provider_defaults_to_workday_start(self) -> None:
        dialog = ManualEntryDialog(["Project A"])
        self.addCleanup(dialog.close)
        self.assertEqual(self._times(dialog), (QTime(9, 0), QTime(10, 0)))

    def test_configured_workday_start_is_used(self) -> None:
        dialog = ManualEntryDialog(["Project A"], workday_start=time(7, 30))
        self.addCleanup(dialog.close)
        self.assertEqual(self._times(dialog), (QTime(7, 30), QTime(8, 30)))

    def test_start_of_day_preset_on_day_with_nothing_logged(self) -> None:
        dialog = self._dialog()  # today continues from 11:15
        dialog.date_edit.setDate(QDate(2026, 9, 22))  # nothing logged
        dialog.start_edit.setTime(QTime(15, 0))
        dialog.start_of_day_button.click()
        self.assertEqual(self._times(dialog), (QTime(9, 0), QTime(10, 0)))
        self.assertEqual(dialog.date_edit.date(), QDate(2026, 9, 22))

    def test_start_of_day_preset_today_ignores_logged_entries(self) -> None:
        dialog = self._dialog()
        dialog.start_of_day_button.click()
        self.assertEqual(self._times(dialog), (QTime(9, 0), QTime(10, 0)))

    def test_start_of_day_preset_today_clamps_end_to_now(self) -> None:
        self.local_now = datetime(2026, 9, 23, 9, 20).astimezone()
        with mock.patch(
            "timecapture.ui.manual_entry_dialog._now", return_value=self.local_now
        ):
            dialog = self._dialog()
            dialog.start_of_day_button.click()
        self.assertEqual(self._times(dialog), (QTime(9, 0), QTime(9, 20)))

    def test_last_hour_preset(self) -> None:
        dialog = self._dialog()
        dialog.last_hour_button.click()
        self.assertEqual(self._times(dialog), (QTime(13, 30), QTime(14, 30)))

    def test_last_hour_preset_moves_past_date_to_today(self) -> None:
        dialog = self._dialog()
        dialog.date_edit.setDate(QDate(2026, 9, 21))
        dialog.last_hour_button.click()
        self.assertEqual(dialog.date_edit.date(), QDate(2026, 9, 23))
        self.assertEqual(self._times(dialog), (QTime(13, 30), QTime(14, 30)))

    def test_presets_survive_date_change(self) -> None:
        dialog = self._dialog()
        dialog.last_hour_button.click()
        dialog.date_edit.setDate(QDate(2026, 9, 21))  # has a logged entry
        self.assertEqual(self._times(dialog), (QTime(13, 30), QTime(14, 30)))

        dialog = self._dialog()
        dialog.date_edit.setDate(QDate(2026, 9, 22))
        dialog.start_of_day_button.click()
        dialog.date_edit.setDate(QDate(2026, 9, 21))
        self.assertEqual(self._times(dialog), (QTime(9, 0), QTime(10, 0)))

    def test_preset_clears_validation_error(self) -> None:
        dialog = self._dialog()
        dialog.show_error("End time must be after start time.")
        self.assertFalse(dialog.error_label.isHidden())
        dialog.start_of_day_button.click()
        self.assertTrue(dialog.error_label.isHidden())
        dialog.show_error("End time must be after start time.")
        dialog.last_hour_button.click()
        self.assertTrue(dialog.error_label.isHidden())

    def test_changing_date_re_defaults(self) -> None:
        dialog = self._dialog()
        dialog.date_edit.setDate(QDate(2026, 9, 21))
        self.assertEqual(self._times(dialog), (QTime(16, 0), QTime(17, 0)))
        dialog.date_edit.setDate(QDate(2026, 9, 22))  # nothing logged
        self.assertEqual(self._times(dialog), (QTime(9, 0), QTime(10, 0)))
        start, end = dialog.selected_datetimes()
        self.assertEqual((start.date(), end - start), (date(2026, 9, 22), timedelta(hours=1)))

    def test_manual_start_edit_survives_date_change(self) -> None:
        dialog = self._dialog()
        dialog.start_edit.setTime(QTime(8, 45))
        dialog.date_edit.setDate(QDate(2026, 9, 21))
        self.assertEqual(self._times(dialog), (QTime(8, 45), QTime(12, 15)))

    def test_manual_end_edit_survives_date_change(self) -> None:
        dialog = self._dialog()
        dialog.end_edit.setTime(QTime(13, 0))
        dialog.date_edit.setDate(QDate(2026, 9, 21))
        self.assertEqual(self._times(dialog), (QTime(11, 15), QTime(13, 0)))

    def test_seconds_in_last_end_round_up_to_avoid_overlap(self) -> None:
        self.last_ends[date(2026, 9, 21)] = datetime(2026, 9, 21, 16, 0, 30).astimezone()
        dialog = self._dialog()
        dialog.date_edit.setDate(QDate(2026, 9, 21))
        self.assertEqual(self._times(dialog), (QTime(16, 1), QTime(17, 1)))


if __name__ == "__main__":
    unittest.main()
