"""Controller logic for the v1.7.6 time-loss fixes, exercised on a stub ``self``.

These call the real controller methods without constructing windows, the tray
or the scheduler. Qt signal wiring (aboutToQuit/commitDataRequest) and what the
tray actually displays are not covered here.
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
from timecapture.timeline import FixedIntervalTimeline


class _Config:
    def __init__(self, interval_minutes: int = 30) -> None:
        self.values = {
            "reminder_interval_minutes": interval_minutes,
            "auto_export_weekly_on_friday": False,
            "auto_export": False,
        }

    def get(self, key, default=None):
        return self.values.get(key, default)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class ControllerTimeLossTests(unittest.TestCase):
    def setUp(self) -> None:
        from timecapture.controller import TimeCaptureController

        self.cls = TimeCaptureController
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = DatabaseManager(Path(self.folder.name) / "test.db")

    def _stub(self, state: str = "idle", started_minutes_ago: float | None = None):
        timeline = FixedIntervalTimeline(30)
        if started_minutes_ago is not None:
            # Set the fields directly rather than via start(): these tests exercise
            # the stepping engine and retry/shutdown logic, not the hour-grid snap
            # start() now applies, and the real-clock-derived active_start here
            # isn't grid-aligned, so going through start() would make the number of
            # boundaries due flaky depending on wall-clock alignment.
            block_start = datetime.now().astimezone() - timedelta(
                minutes=started_minutes_ago
            )
            timeline.active_start = block_start
            timeline.next_boundary = block_start + timedelta(minutes=30)
        ctl = SimpleNamespace(
            state=state,
            timeline=timeline,
            database=self.database,
            config=_Config(),
            logger=MagicMock(),
            scheduler=MagicMock(),
            _prompt_timer=MagicMock(),
            _heartbeat=MagicMock(),
            _reminder_dialog=None,
            _displayed_interval_id=None,
            _capture_failure_reported=False,
            _notify=MagicMock(),
            _update_ui=MagicMock(),
            _attempt_show_pending=MagicMock(),
            _close_reminder=MagicMock(),
            export_now=MagicMock(return_value=True),
            _format_clock=self.cls._format_clock,
        )
        for name in (
            "_capture_due_intervals",
            "_queue_partial",
            "_persist_session_state",
            "_format_span",
            "_finish_day",
            "_build_capture_activities",
            "shutdown",
        ):
            setattr(ctl, name, types.MethodType(getattr(self.cls, name), ctl))
        return ctl

    # --- Bug B: a database error must not stop the clock -------------------

    def test_reminder_write_failure_keeps_clock_and_schedules_retry(self) -> None:
        from PySide6.QtWidgets import QSystemTrayIcon

        ctl = self._stub("running", started_minutes_ago=65)
        original_start = ctl.timeline.active_start
        original_boundary = ctl.timeline.next_boundary

        with patch.object(
            self.database,
            "create_capture_intervals",
            side_effect=sqlite3.OperationalError("database is locked"),
        ):
            before = datetime.now().astimezone()
            self.cls._on_reminder_due(ctl, original_boundary)

        self.assertEqual(ctl.timeline.active_start, original_start)
        self.assertEqual(ctl.timeline.next_boundary, original_boundary)
        self.assertEqual(self.database.list_capture_intervals(), [])
        ctl.scheduler.schedule_at.assert_called_once()
        retry_at = ctl.scheduler.schedule_at.call_args.args[0]
        self.assertAlmostEqual(
            (retry_at - before).total_seconds(), 60, delta=5
        )
        ctl._notify.assert_called_once()
        self.assertIn("retrying", ctl._notify.call_args.args[1])
        self.assertEqual(
            ctl._notify.call_args.args[2], QSystemTrayIcon.MessageIcon.Warning
        )
        ctl.logger.exception.assert_called_once()

    def test_repeated_failures_warn_once_then_success_resumes_schedule(self) -> None:
        ctl = self._stub("running", started_minutes_ago=65)
        failing = patch.object(
            self.database,
            "create_capture_intervals",
            side_effect=sqlite3.OperationalError("database is locked"),
        )
        with failing:
            self.cls._on_reminder_due(ctl, None)
            self.cls._on_reminder_due(ctl, None)
        self.assertEqual(ctl._notify.call_count, 1)
        self.assertEqual(ctl.scheduler.schedule_at.call_count, 2)

        ctl.scheduler.reset_mock()
        self.cls._on_reminder_due(ctl, None)

        self.assertEqual(len(self.database.list_capture_intervals(status="pending")), 2)
        ctl.scheduler.schedule_at.assert_called_once_with(ctl.timeline.next_boundary)
        self.assertFalse(ctl._capture_failure_reported)
        state, active_start = self.database.get_session_state()
        self.assertEqual(state, "running")
        self.assertEqual(active_start, ctl.timeline.active_start.replace(microsecond=0))

    # --- Bug A: shutdown and recovery -------------------------------------

    def test_shutdown_queues_partial_once_and_clears_running_state(self) -> None:
        ctl = self._stub("running", started_minutes_ago=10)
        block_start = ctl.timeline.active_start
        ctl._persist_session_state()
        self.assertEqual(self.database.get_session_state()[0], "running")

        ctl.shutdown("application exit")
        ctl.shutdown("application quit")  # aboutToQuit after tray Exit

        pending = self.database.list_capture_intervals(status="pending")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].start_time, block_start.replace(microsecond=0))
        self.assertEqual(self.database.get_session_state(), ("paused", None))
        self.assertFalse(ctl.timeline.running)

    def test_shutdown_write_failure_leaves_state_recoverable(self) -> None:
        ctl = self._stub("running", started_minutes_ago=10)
        ctl._persist_session_state()
        with patch.object(
            self.database,
            "create_capture_interval",
            side_effect=sqlite3.OperationalError("disk I/O error"),
        ):
            ctl.shutdown("session end")
        self.assertEqual(self.database.get_session_state()[0], "running")
        self.assertTrue(ctl.timeline.running)
        self.assertEqual(ctl.state, "running")

    def test_launch_after_clean_exit_behaves_as_before(self) -> None:
        for state in (None, "idle", "paused"):
            with self.subTest(state=state):
                if state is not None:
                    self.database.set_session_state(state, None)
                ctl = self._stub("idle")
                self.assertIsNone(self.cls._recover_interrupted_session(ctl))
                self.assertEqual(ctl.state, "idle")
                self.assertEqual(self.database.list_capture_intervals(), [])

    def test_launch_after_crash_adds_one_block_and_pauses(self) -> None:
        # active_start must be grid-aligned: recovery now caps at the hour-grid
        # boundary (see timecapture.timeline.next_grid_boundary), and a
        # wall-clock-derived active_start would make the capped duration depend
        # on how close it happens to land to the next :00/:30 mark.
        active_start = datetime(2026, 3, 2, 9, 30).astimezone()
        now = active_start + timedelta(minutes=12)
        self.database.set_session_state("running", active_start)
        ctl = self._stub("idle")

        with patch("timecapture.controller.datetime") as fake_datetime:
            fake_datetime.now.return_value = now
            message = self.cls._recover_interrupted_session(ctl)

        pending = self.database.list_capture_intervals(status="pending")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].start_time, active_start.replace(microsecond=0))
        self.assertAlmostEqual(pending[0].duration_minutes, 12, delta=0.1)
        self.assertEqual(ctl.state, "paused")
        self.assertEqual(self.database.get_session_state(), ("paused", None))
        assert message is not None
        self.assertIn("interrupted", message)
        self.assertIn("added for review — skip it if you were not working", message)
        self.assertIn("Press Resume", message)
        ctl.scheduler.schedule_at.assert_not_called()

    def test_launch_after_long_outage_caps_block_at_one_interval(self) -> None:
        active_start = datetime(2026, 3, 2, 9, 30).astimezone()
        now = active_start + timedelta(hours=14)
        self.database.set_session_state("running", active_start)
        ctl = self._stub("idle")

        with patch("timecapture.controller.datetime") as fake_datetime:
            fake_datetime.now.return_value = now
            self.cls._recover_interrupted_session(ctl)

        pending = self.database.list_capture_intervals(status="pending")
        self.assertEqual(len(pending), 1)
        self.assertAlmostEqual(pending[0].duration_minutes, 30, delta=0.01)

    def test_launch_does_not_duplicate_block_already_queued(self) -> None:
        active_start = datetime.now().astimezone() - timedelta(minutes=12)
        self.database.create_capture_interval(
            active_start, active_start + timedelta(minutes=11)
        )
        self.database.set_session_state("running", active_start)
        ctl = self._stub("idle")

        message = self.cls._recover_interrupted_session(ctl)

        self.assertEqual(len(self.database.list_capture_intervals()), 1)
        self.assertEqual(ctl.state, "paused")
        assert message is not None
        self.assertNotIn("added for review", message)
        self.assertIn("Press Resume", message)

    def test_launch_with_sub_minute_gap_pauses_without_block(self) -> None:
        self.database.set_session_state(
            "running", datetime.now().astimezone() - timedelta(seconds=20)
        )
        ctl = self._stub("idle")
        message = self.cls._recover_interrupted_session(ctl)
        self.assertEqual(self.database.list_capture_intervals(), [])
        self.assertEqual(ctl.state, "paused")
        self.assertIsNotNone(message)

    # --- Bug C: Save & End Day keeps the trailing partial -----------------

    def test_save_and_end_day_queues_trailing_partial(self) -> None:
        ctl = self._stub("running", started_minutes_ago=40)
        ctl._capture_due_intervals(datetime.now().astimezone())
        displayed = self.database.oldest_pending_interval()
        assert displayed is not None
        ctl._displayed_interval_id = displayed.id

        self.cls._save_and_end_day(ctl, ["Project A"], {"Project A": "work"})

        self.assertEqual(
            self.database.list_capture_intervals(status="logged")[0].id, displayed.id
        )
        pending = self.database.list_capture_intervals(status="pending")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].start_time, displayed.end_time)
        self.assertAlmostEqual(pending[0].duration_minutes, 10, delta=0.1)
        self.assertEqual(ctl.state, "idle")
        self.assertEqual(self.database.get_session_state(), ("idle", None))
        title, message = ctl._notify.call_args.args[:2]
        self.assertEqual(title, "Day ended")
        self.assertIn("The last 10 minutes (", message)
        self.assertIn("were added for review", message)

    def test_end_day_message_unchanged_when_nothing_queued(self) -> None:
        ctl = self._stub("running", started_minutes_ago=0)
        self.cls._finish_day(ctl, queue_current_partial=True)
        self.assertEqual(self.database.list_capture_intervals(), [])
        message = ctl._notify.call_args.args[1]
        self.assertEqual(message, "Reminders are off. No intervals are pending.")


if __name__ == "__main__":
    unittest.main()
