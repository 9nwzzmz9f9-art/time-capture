from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from timecapture.timeline import FixedIntervalTimeline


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


if __name__ == "__main__":
    unittest.main()
