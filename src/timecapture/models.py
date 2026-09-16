from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ActivityInput:
    start_time: datetime
    end_time: datetime
    duration_minutes: float
    project: str
    notes: str = ""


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


@dataclass(frozen=True)
class CaptureIntervalRecord:
    id: int
    start_time: datetime
    end_time: datetime
    status: str
    created_at: datetime
    resolved_at: datetime | None = None

    @property
    def duration_minutes(self) -> float:
        return max(0.0, (self.end_time - self.start_time).total_seconds() / 60.0)
