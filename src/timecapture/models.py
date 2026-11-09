from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


VALID_ACTIVITY_SOURCES = {"automatic", "manual"}


@dataclass(frozen=True)
class ActivityInput:
    start_time: datetime
    end_time: datetime
    duration_minutes: float
    project: str
    notes: str = ""
    source: str = "automatic"
    task: str = ""


@dataclass(frozen=True)
class ActivityRecord:
    id: int
    start_time: datetime
    end_time: datetime
    duration_minutes: float
    project: str
    notes: str
    created_at: datetime
    interval_id: int | None = None
    source: str = "automatic"
    task: str = ""
    interval_excluded_minutes: float = 0.0


@dataclass(frozen=True)
class CaptureIntervalRecord:
    id: int
    start_time: datetime
    end_time: datetime
    status: str
    created_at: datetime
    resolved_at: datetime | None = None
    excluded_minutes: float = 0.0

    @property
    def duration_minutes(self) -> float:
        return max(0.0, (self.end_time - self.start_time).total_seconds() / 60.0)
