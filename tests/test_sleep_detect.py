"""Sleep detection: pure heartbeat helpers, bulk skip, and the controller prompt logic.

Controller tests call the real methods on a stub ``self`` (no windows, tray,
timers or modal), like test_time_loss_controller.py. The QMessageBox itself
and the QTimer wiring are not exercised here.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from timecapture.database import DatabaseManager
from timecapture.models import CaptureIntervalRecord
from timecapture.sleep_detect import (
    HEARTBEAT_SECONDS,
    SLEEP_GAP_MULTIPLIER,
    intervals_inside,
    is_sleep_gap,
    sleep_summary,
)
from timecapture.timeline import FixedIntervalTimeline


BASE = datetime(2026, 12, 7, 14, 15).astimezone()


def _record(interval_id: int, start: datetime, minutes: int, status: str = "pending"):
    return CaptureIntervalRecord(
        id=interval_id,
        start_time=start,
        end_time=start + timedelta(minutes=minutes),
        status=status,
        created_at=start,
    )


class IsSleepGapTests(unittest.TestCase):
    def test_defaults(self) -> None:
        self.assertEqual(HEARTBEAT_SECONDS, 60)
        self.assertEqual(SLEEP_GAP_MULTIPLIER, 3)

    def test_thresholds(self) -> None:
        cases = {
            60: False,
            179: False,
            180: True,
            9 * 3600: True,
        }
        for seconds, expected in cases.items():
            with self.subTest(seconds=seconds):
                self.assertIs(
                    is_sleep_gap(BASE, BASE + timedelta(seconds=seconds)), expected
                )

    def test_backwards_clock_is_not_a_gap(self) -> None:
        self.assertFalse(is_sleep_gap(BASE, BASE - timedelta(hours=2)))

    def test_invalid_input_is_not_a_gap(self) -> None:
        self.assertFalse(is_sleep_gap(None, BASE))
        self.assertFalse(is_sleep_gap(BASE, None))
        self.assertFalse(is_sleep_gap("2026-12-07", BASE))  # type: ignore[arg-type]
        naive = datetime(2026, 12, 7, 20, 0)
        self.assertFalse(is_sleep_gap(BASE, naive))
        self.assertFalse(is_sleep_gap(BASE, BASE + timedelta(hours=1), heartbeat_seconds=0))


class IntervalsInsideTests(unittest.TestCase):
    def setUp(self) -> None:
        self.start = BASE
        self.end = BASE + timedelta(hours=3, minutes=25)

    def test_fully_inside_is_included(self) -> None:
        inside = _record(1, BASE + timedelta(minutes=15), 30)
        self.assertEqual(intervals_inside([inside], self.start, self.end), [inside])

    def test_exact_window_edges_are_included(self) -> None:
        exact = _record(1, self.start, 205)
        self.assertEqual(intervals_inside([exact], self.start, self.end), [exact])

    def test_straddling_wake_is_excluded(self) -> None:
        straddle = _record(1, self.end - timedelta(minutes=10), 30)
        self.assertEqual(intervals_inside([straddle], self.start, self.end), [])

    def test_before_window_is_excluded(self) -> None:
        before = _record(1, BASE - timedelta(minutes=45), 30)
        straddle_sleep = _record(2, BASE - timedelta(minutes=15), 30)
        self.assertEqual(
            intervals_inside([before, straddle_sleep], self.start, self.end), []
        )

    def test_non_pending_is_excluded(self) -> None:
        logged = _record(1, BASE + timedelta(minutes=15), 30, status="logged")
        self.assertEqual(intervals_inside([logged], self.start, self.end), [])

    def test_empty(self) -> None:
        self.assertEqual(intervals_inside([], self.start, self.end), [])


class SleepSummaryTests(unittest.TestCase):
    def test_same_day(self) -> None:
        text = sleep_summary(BASE, BASE + timedelta(hours=3, minutes=25))
        self.assertEqual(
            text, "The computer was asleep from 2:15 PM to 5:40 PM (3 h 25 min)."
        )

    def test_overnight_includes_dates(self) -> None:
        start = datetime(2026, 12, 7, 23, 0).astimezone()
        text = sleep_summary(start, start + timedelta(hours=9))
        self.assertIn("Mon, Dec 7 11:00 PM", text)
        self.assertIn("Tue, Dec 8 8:00 AM", text)
        self.assertIn("(9 h)", text)

    def test_short_gap(self) -> None:
        self.assertIn("(4 min)", sleep_summary(BASE, BASE + timedelta(minutes=4)))


class BulkSkipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = DatabaseManager(Path(self.folder.name) / "test.db")
        self.ids = [
            self.database.create_capture_interval(
                BASE + timedelta(minutes=30 * index),
                BASE + timedelta(minutes=30 * (index + 1)),
            )
            for index in range(4)
        ]

    def test_marks_only_given_ids(self) -> None:
        skipped = self.database.skip_capture_intervals(self.ids[1:3])
        self.assertEqual(skipped, 2)
        statuses = {
            record.id: record.status
            for record in self.database.list_capture_intervals()
        }
        self.assertEqual(
            statuses,
            {
                self.ids[0]: "pending",
                self.ids[1]: "skipped",
                self.ids[2]: "skipped",
                self.ids[3]: "pending",
            },
        )

    def test_ignores_non_pending_and_empty(self) -> None:
        self.database.skip_capture_interval(self.ids[0])
        self.assertEqual(self.database.skip_capture_intervals([]), 0)
        self.assertEqual(self.database.skip_capture_intervals([self.ids[0], self.ids[1]]), 1)
        self.assertEqual(self.database.pending_interval_count(), 2)

    def test_single_transaction_rolls_back_on_failure(self) -> None:
        # Fail the second UPDATE: if each id committed separately, the first
        # would already be skipped.
        with self.database.connection() as connection:
            connection.execute(
                f"""
                CREATE TRIGGER fail_second BEFORE UPDATE ON capture_intervals
                WHEN NEW.id = {self.ids[2]}
                BEGIN SELECT RAISE(ABORT, 'boom'); END
                """
            )
        with self.assertRaises(sqlite3.DatabaseError):
            self.database.skip_capture_intervals(self.ids[1:3])
        self.assertEqual(self.database.pending_interval_count(), 4)


class _Config:
    def get(self, key, default=None):
        return {"reminder_interval_minutes": 30}.get(key, default)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class ControllerSleepGapTests(unittest.TestCase):
    def setUp(self) -> None:
        from timecapture.controller import TimeCaptureController

        self.cls = TimeCaptureController
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = DatabaseManager(Path(self.folder.name) / "test.db")

    def _stub(self, state: str, started_hours_ago: float):
        timeline = FixedIntervalTimeline(30)
        self.now = datetime.now().astimezone()
        # Set the fields directly rather than via start(): these tests exercise
        # the sleep-gap skip logic, not the hour-grid snap start() now applies,
        # and a wall-clock-derived start would make the number of boundaries
        # inside the sleep window depend on the time of day the test runs.
        block_start = self.now - timedelta(hours=started_hours_ago)
        timeline.active_start = block_start
        timeline.next_boundary = block_start + timedelta(minutes=30)
        ctl = SimpleNamespace(
            state=state,
            timeline=timeline,
            database=self.database,
            config=_Config(),
            logger=MagicMock(),
            scheduler=MagicMock(),
            _reminder_dialog=None,
            _displayed_interval_id=None,
            _sleep_prompt_open=False,
            _update_ui=MagicMock(),
            _attempt_show_pending=MagicMock(),
            _advance_pending_queue=MagicMock(),
        )
        for name in ("_capture_due_intervals", "_persist_session_state"):
            setattr(ctl, name, types.MethodType(getattr(self.cls, name), ctl))
        return ctl

    def _sleep_9h(self, ctl):
        """Worked 20 minutes, then slept 9 hours. Returns the sleep start."""
        return ctl.timeline.active_start + timedelta(minutes=20)

    def test_running_skip_marks_exactly_the_intervals_inside(self) -> None:
        ctl = self._stub("running", started_hours_ago=9 + 20 / 60)
        sleep_start = self._sleep_9h(ctl)
        asked = MagicMock(return_value=True)

        skipped = self.cls._handle_sleep_gap(ctl, sleep_start, self.now, ask=asked)

        asked.assert_called_once_with()
        intervals = self.database.list_capture_intervals()
        # 9h20m at 30 min = 18 full blocks; the first straddles the sleep start.
        self.assertEqual(len(intervals), 18)
        self.assertEqual(skipped, 17)
        self.assertEqual(intervals[0].status, "pending")
        self.assertLess(intervals[0].start_time, sleep_start)
        self.assertTrue(all(i.status == "skipped" for i in intervals[1:]))
        self.assertEqual(self.database.pending_interval_count(), 1)
        self.assertTrue(
            any("sleep gap" in str(call) for call in ctl.logger.info.call_args_list)
        )
        ctl.scheduler.schedule_at.assert_called_once_with(ctl.timeline.next_boundary)
        ctl._update_ui.assert_called()
        ctl._advance_pending_queue.assert_not_called()

    def test_skip_advances_queue_when_reminder_shows_a_skipped_interval(self) -> None:
        ctl = self._stub("running", started_hours_ago=9 + 20 / 60)
        sleep_start = self._sleep_9h(ctl)
        ctl._capture_due_intervals(self.now)
        ctl._displayed_interval_id = self.database.list_capture_intervals()[1].id

        self.cls._handle_sleep_gap(ctl, sleep_start, self.now, ask=lambda: True)

        ctl._advance_pending_queue.assert_called_once_with()

    def test_keep_leaves_them_pending(self) -> None:
        ctl = self._stub("running", started_hours_ago=9 + 20 / 60)
        skipped = self.cls._handle_sleep_gap(
            ctl, self._sleep_9h(ctl), self.now, ask=lambda: False
        )
        self.assertEqual(skipped, 0)
        self.assertEqual(self.database.pending_interval_count(), 18)
        ctl._attempt_show_pending.assert_called_once_with()

    def test_paused_or_idle_never_asks_or_skips(self) -> None:
        for state in ("paused", "idle"):
            with self.subTest(state=state):
                ctl = self._stub(state, started_hours_ago=9 + 20 / 60)
                ask = MagicMock(return_value=True)
                skipped = self.cls._handle_sleep_gap(
                    ctl, self._sleep_9h(ctl), self.now, ask=ask
                )
                self.assertEqual(skipped, 0)
                ask.assert_not_called()
                self.assertEqual(
                    self.database.list_capture_intervals(status="skipped"), []
                )

    def test_two_minute_gap_never_asks(self) -> None:
        ctl = self._stub("running", started_hours_ago=9 + 20 / 60)
        ask = MagicMock(return_value=True)
        skipped = self.cls._handle_sleep_gap(
            ctl, self.now - timedelta(minutes=2), self.now, ask=ask
        )
        self.assertEqual(skipped, 0)
        ask.assert_not_called()
        self.assertEqual(self.database.list_capture_intervals(), [])

    def test_gap_with_nothing_fully_inside_never_asks(self) -> None:
        # Slept 10 minutes inside one block: the block straddles the gap.
        ctl = self._stub("running", started_hours_ago=0.5)
        ask = MagicMock(return_value=True)
        self.cls._handle_sleep_gap(
            ctl, self.now - timedelta(minutes=10), self.now, ask=ask
        )
        ask.assert_not_called()
        self.assertEqual(self.database.list_capture_intervals(status="skipped"), [])

    def test_heartbeat_first_beat_never_checks(self) -> None:
        ctl = SimpleNamespace(
            _last_heartbeat=None,
            _sleep_prompt_open=False,
            _handle_sleep_gap=MagicMock(),
            logger=MagicMock(),
        )
        self.cls._on_heartbeat(ctl)
        ctl._handle_sleep_gap.assert_not_called()
        self.assertIsNotNone(ctl._last_heartbeat)

        previous = ctl._last_heartbeat - timedelta(hours=9)
        ctl._last_heartbeat = previous
        self.cls._on_heartbeat(ctl)
        ctl._handle_sleep_gap.assert_called_once()
        self.assertEqual(ctl._handle_sleep_gap.call_args.args[0], previous)
        self.assertGreater(ctl._last_heartbeat, previous)

    def test_heartbeat_does_not_reenter_while_prompt_open(self) -> None:
        ctl = SimpleNamespace(
            _last_heartbeat=datetime.now().astimezone() - timedelta(hours=9),
            _sleep_prompt_open=True,
            _handle_sleep_gap=MagicMock(),
            logger=MagicMock(),
        )
        self.cls._on_heartbeat(ctl)
        ctl._handle_sleep_gap.assert_not_called()


if __name__ == "__main__":
    unittest.main()
