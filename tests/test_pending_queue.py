from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from timecapture.models import CaptureIntervalRecord
from timecapture.pending_queue import interval_by_id, next_pending_id, queue_position


def _intervals(*ids: int) -> list[CaptureIntervalRecord]:
    start = datetime(2026, 12, 7, 9, 0)
    return [
        CaptureIntervalRecord(
            id=interval_id,
            start_time=start + timedelta(minutes=30 * index),
            end_time=start + timedelta(minutes=30 * (index + 1)),
            status="pending",
            created_at=start,
        )
        for index, interval_id in enumerate(ids)
    ]


class NextPendingIdTests(unittest.TestCase):
    def setUp(self) -> None:
        # Ids deliberately out of numeric order: position comes from the list.
        self.queue = _intervals(7, 3, 9, 4, 12)

    def test_forward_and_backward(self) -> None:
        self.assertEqual(next_pending_id(self.queue, 9, 1), 4)
        self.assertEqual(next_pending_id(self.queue, 9, -1), 3)

    def test_clamped_at_each_end(self) -> None:
        self.assertEqual(next_pending_id(self.queue, 7, -1), 7)
        self.assertEqual(next_pending_id(self.queue, 12, 1), 12)

    def test_unknown_or_missing_current_id(self) -> None:
        for current in (None, 99):
            self.assertEqual(next_pending_id(self.queue, current, 1), 7)
            self.assertEqual(next_pending_id(self.queue, current, -1), 12)

    def test_empty_list(self) -> None:
        self.assertIsNone(next_pending_id([], 1, 1))
        self.assertIsNone(next_pending_id([], None, -1))

    def test_single_item(self) -> None:
        single = _intervals(5)
        self.assertEqual(next_pending_id(single, 5, 1), 5)
        self.assertEqual(next_pending_id(single, 5, -1), 5)
        self.assertEqual(next_pending_id(single, None, 1), 5)


class QueuePositionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.queue = _intervals(7, 3, 9, 4, 12)

    def test_middle(self) -> None:
        self.assertEqual(queue_position(self.queue, 3), (2, 5))

    def test_first(self) -> None:
        self.assertEqual(queue_position(self.queue, 7), (1, 5))

    def test_unknown_id_counts_as_first(self) -> None:
        self.assertEqual(queue_position(self.queue, 99), (1, 5))
        self.assertEqual(queue_position(self.queue, None), (1, 5))

    def test_empty(self) -> None:
        self.assertEqual(queue_position([], 3), (0, 0))

    def test_interval_by_id(self) -> None:
        self.assertEqual(interval_by_id(self.queue, 4).id, 4)
        self.assertIsNone(interval_by_id(self.queue, 99))
        self.assertIsNone(interval_by_id(self.queue, None))


if __name__ == "__main__":
    unittest.main()
