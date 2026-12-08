from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class TimeInterval:
    start_time: datetime
    end_time: datetime

    @property
    def duration_minutes(self) -> float:
        return max(0.0, (self.end_time - self.start_time).total_seconds() / 60.0)


class FixedIntervalTimeline:
    """Maintain capture boundaries independently from reminder responses."""

    def __init__(self, interval_minutes: int) -> None:
        if interval_minutes < 1:
            raise ValueError("Interval must be at least one minute.")
        self.interval_minutes = interval_minutes
        self.active_start: datetime | None = None
        self.next_boundary: datetime | None = None

    @property
    def running(self) -> bool:
        return self.active_start is not None and self.next_boundary is not None

    def start(self, now: datetime) -> None:
        self.active_start = now
        self.next_boundary = now + timedelta(minutes=self.interval_minutes)

    def preview_due(
        self, now: datetime
    ) -> tuple[list[TimeInterval], datetime | None]:
        """Return the intervals due at ``now`` and the boundary to commit, without mutating.

        The returned boundary is the new ``active_start`` once the intervals are
        safely stored; it is ``None`` when nothing is due.
        """
        closed: list[TimeInterval] = []
        if self.active_start is None or self.next_boundary is None:
            return closed, None
        start = self.active_start
        boundary = self.next_boundary
        step = timedelta(minutes=self.interval_minutes)
        while boundary <= now:
            closed.append(TimeInterval(start, boundary))
            start = boundary
            boundary = boundary + step
        return closed, (start if closed else None)

    def commit_boundary(self, new_boundary: datetime | None) -> None:
        """Advance the clock to ``new_boundary`` as returned by :meth:`preview_due`."""
        if new_boundary is None or self.active_start is None:
            return
        if new_boundary <= self.active_start:
            return
        self.active_start = new_boundary
        self.next_boundary = new_boundary + timedelta(minutes=self.interval_minutes)

    def close_due(self, now: datetime) -> list[TimeInterval]:
        closed, new_boundary = self.preview_due(now)
        self.commit_boundary(new_boundary)
        return closed

    def pause(self, now: datetime) -> TimeInterval | None:
        partial = self._close_partial(now)
        self.active_start = None
        self.next_boundary = None
        return partial

    def stop(self, now: datetime) -> TimeInterval | None:
        return self.pause(now)

    def _close_partial(self, now: datetime) -> TimeInterval | None:
        if self.active_start is None or now <= self.active_start:
            return None
        return TimeInterval(self.active_start, now)


MIN_RECOVERY_MINUTES = 1.0


def recovery_interval(
    active_start: datetime, now: datetime, interval_minutes: int
) -> TimeInterval | None:
    """Return the single block to restore after an unclean shutdown, if any.

    Only the block that was in progress is restored, and never past its own
    scheduled end: from ``active_start`` to ``min(active_start + interval, now)``.
    """
    if active_start > now:
        return None
    end_time = min(active_start + timedelta(minutes=interval_minutes), now)
    interval = TimeInterval(active_start, end_time)
    if interval.duration_minutes < MIN_RECOVERY_MINUTES:
        return None
    return interval
