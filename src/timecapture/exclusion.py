"""Validate non-worked time and allocate only worked minutes to projects."""
from __future__ import annotations


def worked_minutes(interval_minutes: float, excluded_minutes: float) -> float:
    elapsed = float(interval_minutes)
    excluded = float(excluded_minutes)
    if elapsed <= 0:
        raise ValueError("Capture interval must have a positive duration.")
    if not (0 <= excluded < elapsed):
        raise ValueError("Excluded time must be nonnegative and less than the interval.")
    return elapsed - excluded


def allocate_minutes(interval_minutes: float, excluded_minutes: float, projects: int) -> float:
    if projects < 1:
        raise ValueError("Select at least one project.")
    return worked_minutes(interval_minutes, excluded_minutes) / projects
