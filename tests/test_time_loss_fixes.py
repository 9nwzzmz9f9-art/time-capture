"""v1.7.6 time-loss fixes: crash recovery, atomic capture writes, session state."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from timecapture.database import DatabaseManager
from timecapture.timeline import FixedIntervalTimeline, TimeInterval, recovery_interval


START = datetime(2026, 8, 5, 8, 0, tzinfo=timezone.utc)


class RecoveryIntervalTests(unittest.TestCase):
    def test_normal_case_runs_from_active_start_to_now(self) -> None:
        interval = recovery_interval(START, START + timedelta(minutes=12), 30)
        self.assertEqual(interval, TimeInterval(START, START + timedelta(minutes=12)))

    def test_gap_under_one_minute_returns_none(self) -> None:
        self.assertIsNone(recovery_interval(START, START + timedelta(seconds=59), 30))
        self.assertIsNone(recovery_interval(START, START, 30))

    def test_active_start_in_future_returns_none(self) -> None:
        self.assertIsNone(recovery_interval(START + timedelta(minutes=5), START, 30))

    def test_gap_longer_than_interval_is_capped_at_one_interval(self) -> None:
        interval = recovery_interval(START, START + timedelta(hours=9), 30)
        self.assertEqual(interval, TimeInterval(START, START + timedelta(minutes=30)))

    def test_mixed_offsets_compare_by_instant(self) -> None:
        eastern = timezone(timedelta(hours=-5))
        now = (START + timedelta(minutes=20)).astimezone(eastern)
        interval = recovery_interval(START, now, 30)
        assert interval is not None
        self.assertAlmostEqual(interval.duration_minutes, 20.0)


class PreviewCommitTests(unittest.TestCase):
    def _timeline(self) -> FixedIntervalTimeline:
        timeline = FixedIntervalTimeline(30)
        timeline.start(START)
        return timeline

    def test_preview_does_not_mutate(self) -> None:
        timeline = self._timeline()
        intervals, boundary = timeline.preview_due(START + timedelta(minutes=70))
        self.assertEqual(len(intervals), 2)
        self.assertEqual(boundary, START + timedelta(minutes=60))
        self.assertEqual(timeline.active_start, START)
        self.assertEqual(timeline.next_boundary, START + timedelta(minutes=30))

    def test_preview_with_nothing_due_returns_no_boundary(self) -> None:
        timeline = self._timeline()
        self.assertEqual(timeline.preview_due(START + timedelta(minutes=29)), ([], None))
        idle = FixedIntervalTimeline(30)
        self.assertEqual(idle.preview_due(START), ([], None))

    def test_commit_advances_clock(self) -> None:
        timeline = self._timeline()
        _intervals, boundary = timeline.preview_due(START + timedelta(minutes=70))
        timeline.commit_boundary(boundary)
        self.assertEqual(timeline.active_start, START + timedelta(minutes=60))
        self.assertEqual(timeline.next_boundary, START + timedelta(minutes=90))

    def test_commit_none_or_stale_boundary_is_noop(self) -> None:
        timeline = self._timeline()
        timeline.commit_boundary(None)
        timeline.commit_boundary(START - timedelta(minutes=30))
        self.assertEqual(timeline.active_start, START)
        self.assertEqual(timeline.next_boundary, START + timedelta(minutes=30))

    def test_close_due_matches_two_step_path(self) -> None:
        offsets = [0, 29, 30, 31, 59, 60, 61, 95, 179, 180, 600]
        for interval_minutes in (1, 15, 30, 60):
            for offset in offsets:
                with self.subTest(interval=interval_minutes, offset=offset):
                    now = START + timedelta(minutes=offset)
                    legacy = FixedIntervalTimeline(interval_minutes)
                    legacy.start(START)
                    two_step = FixedIntervalTimeline(interval_minutes)
                    two_step.start(START)

                    closed = legacy.close_due(now)
                    previewed, boundary = two_step.preview_due(now)
                    two_step.commit_boundary(boundary)

                    self.assertEqual(closed, previewed)
                    self.assertEqual(len(closed), offset // interval_minutes)
                    self.assertEqual(legacy.active_start, two_step.active_start)
                    self.assertEqual(legacy.next_boundary, two_step.next_boundary)

    def test_close_due_repeated_calls_stay_contiguous(self) -> None:
        timeline = self._timeline()
        first = timeline.close_due(START + timedelta(minutes=65))
        second = timeline.close_due(START + timedelta(minutes=125))
        self.assertEqual(
            [(i.start_time, i.end_time) for i in first + second],
            [
                (START + timedelta(minutes=30 * n), START + timedelta(minutes=30 * (n + 1)))
                for n in range(4)
            ],
        )


class CreateCaptureIntervalsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = DatabaseManager(Path(self.folder.name) / "test.db")
        self.start = datetime(2026, 8, 5, 8, 0).astimezone()
        self.intervals = [
            TimeInterval(
                self.start + timedelta(minutes=30 * n),
                self.start + timedelta(minutes=30 * (n + 1)),
            )
            for n in range(3)
        ]

    def test_writes_all_intervals_in_one_transaction(self) -> None:
        commits = 0
        original = self.database.connection

        def counting_connection():
            nonlocal commits
            commits += 1
            return original()

        with patch.object(self.database, "connection", side_effect=counting_connection):
            ids = self.database.create_capture_intervals(self.intervals)

        self.assertEqual(commits, 1)
        self.assertEqual(len(set(ids)), 3)
        stored = self.database.list_capture_intervals(status="pending")
        self.assertEqual([record.id for record in stored], ids)
        self.assertEqual(
            [(r.start_time, r.end_time) for r in stored],
            [(i.start_time, i.end_time) for i in self.intervals],
        )

    def test_empty_batch_is_noop(self) -> None:
        self.assertEqual(self.database.create_capture_intervals([]), [])

    def test_duplicates_return_existing_ids_without_new_rows(self) -> None:
        first = self.database.create_capture_intervals(self.intervals)
        second = self.database.create_capture_intervals(self.intervals)
        single = self.database.create_capture_interval(
            self.intervals[1].start_time, self.intervals[1].end_time
        )
        self.assertEqual(first, second)
        self.assertEqual(single, first[1])
        self.assertEqual(len(self.database.list_capture_intervals()), 3)

    def test_bad_interval_rolls_back_whole_batch(self) -> None:
        bad = TimeInterval(self.start + timedelta(hours=5), self.start + timedelta(hours=4))
        batch = [self.intervals[0], self.intervals[1], bad, self.intervals[2]]
        with self.assertRaises(ValueError):
            self.database.create_capture_intervals(batch)
        self.assertEqual(self.database.list_capture_intervals(), [])

    def test_database_error_mid_batch_rolls_back(self) -> None:
        original = DatabaseManager._insert_capture_interval
        calls = 0

        def failing_insert(connection, start_time, end_time):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise sqlite3.OperationalError("disk I/O error")
            return original(connection, start_time, end_time)

        with patch.object(DatabaseManager, "_insert_capture_interval", side_effect=failing_insert):
            with self.assertRaises(sqlite3.OperationalError):
                self.database.create_capture_intervals(self.intervals)
        self.assertEqual(calls, 3)
        self.assertEqual(self.database.list_capture_intervals(), [])


class SessionStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "test.db"
        self.database = DatabaseManager(self.path)

    def test_default_is_idle_without_start(self) -> None:
        self.assertEqual(self.database.get_session_state(), ("idle", None))

    def test_round_trip_running_with_timezone_aware_start(self) -> None:
        tz = timezone(timedelta(hours=5, minutes=30))
        active_start = datetime(2026, 12, 7, 9, 15, 42, 123456, tzinfo=tz)
        self.database.set_session_state("running", active_start)

        state, loaded = DatabaseManager(self.path).get_session_state()

        self.assertEqual(state, "running")
        assert loaded is not None
        self.assertIsNotNone(loaded.utcoffset())
        self.assertEqual(loaded, active_start.replace(microsecond=0))

    def test_round_trip_cleared_start(self) -> None:
        self.database.set_session_state("running", datetime.now().astimezone())
        self.database.set_session_state("paused", None)
        self.assertEqual(self.database.get_session_state(), ("paused", None))
        with self.database.connection() as connection:
            rows = dict(
                connection.execute(
                    "SELECT key, value FROM settings WHERE key LIKE 'session_%'"
                ).fetchall()
            )
        self.assertEqual(rows, {"session_state": "paused", "session_active_start": ""})

    def test_unknown_state_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.database.set_session_state("sleeping", None)

    def test_corrupt_values_read_as_idle(self) -> None:
        with self.database.connection() as connection:
            connection.executemany(
                "INSERT INTO settings(key, value) VALUES (?, ?)",
                (("session_state", "bogus"), ("session_active_start", "not-a-date")),
            )
        self.assertEqual(self.database.get_session_state(), ("idle", None))


class WriteFailureKeepsClockTests(unittest.TestCase):
    """The preview -> write -> commit seam used by the controller."""

    def test_failed_write_does_not_advance_boundary_and_retry_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            start = datetime(2026, 8, 5, 8, 0).astimezone()
            timeline = FixedIntervalTimeline(30)
            timeline.start(start)
            now = start + timedelta(minutes=95)

            def capture() -> int:
                intervals, boundary = timeline.preview_due(now)
                database.create_capture_intervals(intervals)
                timeline.commit_boundary(boundary)
                return len(intervals)

            with patch.object(
                database,
                "create_capture_intervals",
                side_effect=sqlite3.OperationalError("database is locked"),
            ):
                with self.assertRaises(sqlite3.OperationalError):
                    capture()

            self.assertEqual(timeline.active_start, start)
            self.assertEqual(timeline.next_boundary, start + timedelta(minutes=30))
            self.assertEqual(database.list_capture_intervals(), [])

            self.assertEqual(capture(), 3)
            self.assertEqual(timeline.active_start, start + timedelta(minutes=90))
            self.assertEqual(len(database.list_capture_intervals(status="pending")), 3)


if __name__ == "__main__":
    unittest.main()
