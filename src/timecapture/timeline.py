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


MIN_FIRST_BLOCK_SECONDS = 60


def next_grid_boundary(now: datetime, interval_minutes: int) -> datetime:
    """Return the next hour-aligned grid point strictly after ``now``.

    Grid points are the top of ``now``'s hour plus whole multiples of
    ``interval_minutes`` (e.g. interval 15 lands on :00/:15/:30/:45; interval
    25 lands on :25/:50/... relative to the hour). A ``now`` that already sits
    on a grid point gets the following one, never a zero-length block. If the
    nearest grid point is less than :data:`MIN_FIRST_BLOCK_SECONDS` after
    ``now``, the following one is returned instead to avoid a degenerate
    sub-minute first block.
    """
    top_of_hour = now.replace(minute=0, second=0, microsecond=0)
    step = timedelta(minutes=interval_minutes)
    steps_elapsed = (now - top_of_hour) // step
    boundary = top_of_hour + (steps_elapsed + 1) * step
    while boundary <= now:
        boundary += step
    if (boundary - now) < timedelta(seconds=MIN_FIRST_BLOCK_SECONDS):
        boundary += step
    return boundary


class FixedIntervalTimeline:
    """Maintain capture boundaries independently from reminder responses.

    The first boundary after a start or resume is snapped to the hour-aligned
    grid (see :func:`next_grid_boundary`) so prompts land on round clock times
    rather than drifting from whenever the user happened to click Start. Every
    boundary after that steps by exactly ``interval_minutes`` from the snapped
    anchor; only the first one re-anchors to the wall clock.
    """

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
        self.next_boundary = next_grid_boundary(now, self.interval_minutes)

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
    scheduled end: from ``active_start`` to
    ``min(next_grid_boundary(active_start, interval_minutes), now)``. For an
    ``active_start`` already on the grid (a committed boundary) this is
    exactly ``active_start + interval``; for an off-grid first-block start it
    is the grid point the first block was snapped to, so recovery never
    claims time the app never captured.
    """
    if active_start > now:
        return None
    end_time = min(next_grid_boundary(active_start, interval_minutes), now)
    interval = TimeInterval(active_start, end_time)
    if interval.duration_minutes < MIN_RECOVERY_MINUTES:
        return None
    return interval
