from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from timecapture.timeline import (
    MIN_RECOVERY_MINUTES,
    FixedIntervalTimeline,
    TimeInterval,
    next_grid_boundary,
    recovery_interval,
)


class FixedIntervalTimelineTests(unittest.TestCase):
    def test_missed_boundaries_are_closed_without_drift(self) -> None:
        start = datetime(2026, 8, 5, 8, 0, tzinfo=timezone.utc)
        timeline = FixedIntervalTimeline(30)
        timeline.start(start)

        closed = timeline.close_due(start + timedelta(minutes=70))

        self.assertEqual(len(closed), 2)
        self.assertEqual(closed[0].start_time, start)
        self.assertEqual(closed[0].end_time, start + timedelta(minutes=30))
        self.assertEqual(closed[1].start_time, start + timedelta(minutes=30))
        self.assertEqual(closed[1].end_time, start + timedelta(minutes=60))
        self.assertEqual(timeline.active_start, start + timedelta(minutes=60))
        self.assertEqual(timeline.next_boundary, start + timedelta(minutes=90))

    def test_pause_closes_only_current_partial_interval(self) -> None:
        start = datetime(2026, 8, 5, 8, 0, tzinfo=timezone.utc)
        timeline = FixedIntervalTimeline(30)
        timeline.start(start)
        timeline.close_due(start + timedelta(minutes=65))

        partial = timeline.pause(start + timedelta(minutes=70))

        self.assertIsNotNone(partial)
        assert partial is not None
        self.assertEqual(partial.start_time, start + timedelta(minutes=60))
        self.assertEqual(partial.end_time, start + timedelta(minutes=70))
        self.assertFalse(timeline.running)

    def test_start_snaps_first_boundary_to_grid_then_steps_on_interval(self) -> None:
        start = datetime(2026, 8, 5, 9, 7, tzinfo=timezone.utc)
        timeline = FixedIntervalTimeline(30)
        timeline.start(start)

        self.assertEqual(timeline.active_start, start)
        self.assertEqual(
            timeline.next_boundary, datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        )

        closed = timeline.close_due(datetime(2026, 8, 5, 10, 5, tzinfo=timezone.utc))

        self.assertEqual(len(closed), 2)
        self.assertEqual(closed[0].start_time, start)
        self.assertEqual(
            closed[0].end_time, datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        )
        self.assertEqual(
            closed[1].start_time, datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        )
        self.assertEqual(
            closed[1].end_time, datetime(2026, 8, 5, 10, 0, tzinfo=timezone.utc)
        )
        self.assertEqual(
            timeline.active_start, datetime(2026, 8, 5, 10, 0, tzinfo=timezone.utc)
        )
        self.assertEqual(
            timeline.next_boundary, datetime(2026, 8, 5, 10, 30, tzinfo=timezone.utc)
        )

    def test_start_with_non_divisor_interval_snaps_and_steps(self) -> None:
        start = datetime(2026, 8, 5, 9, 7, tzinfo=timezone.utc)
        timeline = FixedIntervalTimeline(25)
        timeline.start(start)

        self.assertEqual(
            timeline.next_boundary, datetime(2026, 8, 5, 9, 25, tzinfo=timezone.utc)
        )

        closed = timeline.close_due(datetime(2026, 8, 5, 10, 16, tzinfo=timezone.utc))

        self.assertEqual(
            [i.end_time for i in closed],
            [
                datetime(2026, 8, 5, 9, 25, tzinfo=timezone.utc),
                datetime(2026, 8, 5, 9, 50, tzinfo=timezone.utc),
                datetime(2026, 8, 5, 10, 15, tzinfo=timezone.utc),
            ],
        )
        self.assertEqual(
            timeline.active_start, datetime(2026, 8, 5, 10, 15, tzinfo=timezone.utc)
        )
        self.assertEqual(
            timeline.next_boundary, datetime(2026, 8, 5, 10, 40, tzinfo=timezone.utc)
        )


class NextGridBoundaryTests(unittest.TestCase):
    def test_sub_minute_gap_rolls_to_following_grid_point(self) -> None:
        now = datetime(2026, 8, 5, 9, 14, 30, tzinfo=timezone.utc)
        self.assertEqual(
            next_grid_boundary(now, 15), datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        )

    def test_now_exactly_on_grid_point_returns_the_next_one(self) -> None:
        now = datetime(2026, 8, 5, 9, 15, 0, tzinfo=timezone.utc)
        self.assertEqual(
            next_grid_boundary(now, 15), datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        )

    def test_normal_snap_with_no_roll(self) -> None:
        now = datetime(2026, 8, 5, 9, 16, 0, tzinfo=timezone.utc)
        self.assertEqual(
            next_grid_boundary(now, 15), datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        )

    def test_non_divisor_interval_snaps_relative_to_the_hour(self) -> None:
        now = datetime(2026, 8, 5, 9, 7, tzinfo=timezone.utc)
        self.assertEqual(
            next_grid_boundary(now, 25), datetime(2026, 8, 5, 9, 25, tzinfo=timezone.utc)
        )


class RecoveryIntervalGridTests(unittest.TestCase):
    def test_off_grid_active_start_caps_at_the_grid_point_it_was_snapped_to(self) -> None:
        active_start = datetime(2026, 8, 5, 9, 7, tzinfo=timezone.utc)
        now = datetime(2026, 8, 5, 9, 40, tzinfo=timezone.utc)

        interval = recovery_interval(active_start, now, 30)

        self.assertEqual(
            interval,
            TimeInterval(active_start, datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)),
        )

    def test_on_grid_active_start_behaves_as_a_plain_interval_step(self) -> None:
        active_start = datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        now = datetime(2026, 8, 5, 9, 40, tzinfo=timezone.utc)

        interval = recovery_interval(active_start, now, 30)

        self.assertEqual(interval, TimeInterval(active_start, now))

    def test_duration_below_minimum_still_returns_none(self) -> None:
        active_start = datetime(2026, 8, 5, 9, 30, tzinfo=timezone.utc)
        now = active_start + timedelta(seconds=30)

        self.assertLess(30 / 60.0, MIN_RECOVERY_MINUTES)
        self.assertIsNone(recovery_interval(active_start, now, 30))


if __name__ == "__main__":
    unittest.main()
