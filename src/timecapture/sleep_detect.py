"""Detect that the computer slept while Time Capture was open.

A heartbeat timer records the wall-clock time of each beat. While the process
is suspended (sleep, hibernation, fast startup) no beats run but the clock keeps
moving, so the next beat arrives far later than expected. No platform APIs.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

from timecapture.models import CaptureIntervalRecord


HEARTBEAT_SECONDS = 60
SLEEP_GAP_MULTIPLIER = 3


def is_sleep_gap(
    previous_beat: datetime | None,
    now: datetime | None,
    heartbeat_seconds: int = HEARTBEAT_SECONDS,
    multiplier: int = SLEEP_GAP_MULTIPLIER,
) -> bool:
    """True when ``now`` is at least ``heartbeat_seconds * multiplier`` after the last beat.

    A normal beat, a clock that moved backwards, or invalid input is never a gap.
    """
    if not isinstance(previous_beat, datetime) or not isinstance(now, datetime):
        return False
    if heartbeat_seconds <= 0 or multiplier <= 0:
        return False
    try:
        elapsed = now - previous_beat
    except TypeError:
        # Mixing naive and timezone-aware values.
        return False
    return elapsed >= timedelta(seconds=heartbeat_seconds * multiplier)


def intervals_inside(
    intervals: Sequence[CaptureIntervalRecord], start: datetime, end: datetime
) -> list[CaptureIntervalRecord]:
    """Return the pending intervals that lie entirely within ``[start, end]``.

    An interval that began before ``start`` or ends after ``end`` is left out:
    part of it may have been worked.
    """
    return [
        interval
        for interval in intervals
        if interval.status == "pending"
        and interval.start_time >= start
        and interval.end_time <= end
    ]


def format_duration(elapsed: timedelta) -> str:
    total_minutes = max(0, round(elapsed.total_seconds() / 60))
    hours, minutes = divmod(total_minutes, 60)
    if hours and minutes:
        return f"{hours} h {minutes} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"


def _clock(value: datetime) -> str:
    return value.strftime("%I:%M %p").lstrip("0")


def _day_and_clock(value: datetime) -> str:
    return f"{value.strftime('%a, %b %d').replace(' 0', ' ')} {_clock(value)}"


def sleep_summary(start: datetime, end: datetime) -> str:
    """Describe the sleep window: "... asleep from 2:15 PM to 5:40 PM (3 h 25 min)"."""
    if start.date() == end.date():
        span = f"from {_clock(start)} to {_clock(end)}"
    else:
        span = f"from {_day_and_clock(start)} to {_day_and_clock(end)}"
    return f"The computer was asleep {span} ({format_duration(end - start)})."
