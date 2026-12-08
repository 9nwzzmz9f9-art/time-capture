"""Default Start/End times for the Add Time dialog (no Qt dependency)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta


def default_times(
    selected_date: date,
    now: datetime,
    last_end: datetime | None,
    workday_start: time = time(9, 0),
    block: timedelta = timedelta(hours=1),
) -> tuple[datetime, datetime]:
    """Return the default (start, end) block for backfilling ``selected_date``.

    a. Continue from ``last_end`` when it falls on ``selected_date``; an end in
       the future is clamped to ``now`` (falling through to b if that leaves
       no time).
    b. For today, a block starting at ``workday_start`` and ending no later
       than ``now``; before the workday starts (or when something logged today
       ends at or after ``now``), a block ending at ``now``.
    c. For any other date, a block starting at ``workday_start``.

    Results are timezone-aware when ``now`` is and naive when it is naive.
    """
    if block <= timedelta(0):
        raise ValueError("block must be positive")
    tzinfo = now.tzinfo
    last_end = _match_awareness(last_end, tzinfo)

    logged_on_date = last_end is not None and last_end.date() == selected_date
    if logged_on_date:
        start = last_end
        end = start + block
        if end > now:
            end = now
        # The dialog edits a single date, so the end cannot reach midnight.
        day_end = datetime.combine(selected_date, time(23, 59), start.tzinfo)
        if end > day_end:
            end = day_end
        if start < end:
            return start, end

    if selected_date == now.date():
        day_start = datetime.combine(selected_date, workday_start, tzinfo)
        if not logged_on_date and now > day_start:
            # First entry of the day: most likely "since I got to work".
            return day_start, min(day_start + block, now)
        end = now
        start = end - block
        if start.date() != selected_date:
            # The dialog edits a single date, so never cross midnight.
            start = datetime.combine(selected_date, time(0, 0), tzinfo)
        if start >= end:
            end = start + block
        return start, end

    start = datetime.combine(selected_date, workday_start, tzinfo)
    return start, start + block


def start_of_day_times(
    selected_date: date,
    now: datetime,
    workday_start: time = time(9, 0),
    block: timedelta = timedelta(hours=1),
) -> tuple[datetime, datetime]:
    """The "Start of day" preset: ``workday_start`` plus ``block``.

    For today the end is clamped to ``now`` unless that would leave no time
    (``now`` at or before the workday start).
    """
    start = datetime.combine(selected_date, workday_start, now.tzinfo)
    end = start + block
    if selected_date == now.date() and start < now < end:
        end = now
    return start, end


def last_hour_times(
    now: datetime, block: timedelta = timedelta(hours=1)
) -> tuple[datetime, datetime]:
    """The "Last hour" preset: ``block`` ending at ``now``, kept on today's date."""
    start = max(now - block, datetime.combine(now.date(), time(0, 0), now.tzinfo))
    return start, now


def _match_awareness(value: datetime | None, tzinfo) -> datetime | None:
    """Give ``value`` the same naive/aware kind as ``now`` so comparisons work.

    The wall-clock time is kept, matching how stored activities are displayed.
    """
    if value is None:
        return None
    if tzinfo is None and value.tzinfo is not None:
        return value.replace(tzinfo=None)
    if tzinfo is not None and value.tzinfo is None:
        return value.replace(tzinfo=tzinfo)
    return value
