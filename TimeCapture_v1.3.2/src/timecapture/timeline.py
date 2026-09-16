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

    def close_due(self, now: datetime) -> list[TimeInterval]:
        closed: list[TimeInterval] = []
        while (
            self.active_start is not None
            and self.next_boundary is not None
            and self.next_boundary <= now
        ):
            closed.append(TimeInterval(self.active_start, self.next_boundary))
            self.active_start = self.next_boundary
            self.next_boundary = self.next_boundary + timedelta(
                minutes=self.interval_minutes
            )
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
