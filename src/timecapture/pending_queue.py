"""Navigation through the pending interval queue (oldest first). No Qt."""

from __future__ import annotations

from typing import Sequence

from .models import CaptureIntervalRecord


def _index_of(intervals: Sequence[CaptureIntervalRecord], interval_id: int | None) -> int | None:
    if interval_id is None:
        return None
    for index, interval in enumerate(intervals):
        if interval.id == interval_id:
            return index
    return None


def interval_by_id(
    intervals: Sequence[CaptureIntervalRecord], interval_id: int | None
) -> CaptureIntervalRecord | None:
    index = _index_of(intervals, interval_id)
    return intervals[index] if index is not None else None


def next_pending_id(
    intervals: Sequence[CaptureIntervalRecord], current_id: int | None, direction: int
) -> int | None:
    """Return the id ``direction`` steps from ``current_id``, clamped at both ends.

    +1 moves to newer intervals, -1 to older ones. If ``current_id`` is None or
    no longer pending, +1 lands on the oldest and -1 on the newest. Returns None
    only when there is nothing pending.
    """
    if not intervals:
        return None
    index = _index_of(intervals, current_id)
    if index is None:
        return intervals[0].id if direction >= 0 else intervals[-1].id
    target = min(len(intervals) - 1, max(0, index + direction))
    return intervals[target].id


def queue_position(
    intervals: Sequence[CaptureIntervalRecord], current_id: int | None
) -> tuple[int, int]:
    """Return the 1-based position of ``current_id`` and the queue length.

    An unknown id counts as position 1 so the counter never reads "0 of N".
    """
    if not intervals:
        return 0, 0
    index = _index_of(intervals, current_id)
    return (index + 1 if index is not None else 1), len(intervals)
