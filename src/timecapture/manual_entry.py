from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from timecapture.database import DatabaseManager
from timecapture.models import ActivityInput


@dataclass(frozen=True)
class TimeOverlap:
    start_time: datetime
    end_time: datetime
    kind: str  # "logged" or "pending"


class ManualEntryManager:
    """Validate and create manual backfill activity without touching the capture clock."""

    def __init__(self, database: DatabaseManager) -> None:
        self.database = database

    def find_overlaps(self, start_time: datetime, end_time: datetime) -> list[TimeOverlap]:
        self._validate_times(start_time, end_time)
        overlaps: dict[tuple[datetime, datetime, str], TimeOverlap] = {}

        for activity in self.database.list_activities():
            if activity.start_time < end_time and activity.end_time > start_time:
                key = (activity.start_time, activity.end_time, "logged")
                overlaps[key] = TimeOverlap(*key)

        for interval in self.database.list_capture_intervals(status="pending"):
            if interval.start_time < end_time and interval.end_time > start_time:
                key = (interval.start_time, interval.end_time, "pending")
                overlaps[key] = TimeOverlap(*key)

        return sorted(
            overlaps.values(),
            key=lambda item: (item.start_time, item.end_time, item.kind),
        )

    def create_entry(
        self,
        start_time: datetime,
        end_time: datetime,
        projects: list[str],
        notes_by_project: dict[str, str],
        tasks_by_project: dict[str, str] | None = None,
    ) -> list[int]:
        self._validate_times(start_time, end_time)
        clean_projects = [project.strip() for project in projects if project.strip()]
        if not clean_projects:
            raise ValueError("Select at least one project.")

        task_values = tasks_by_project or {}
        elapsed_minutes = (end_time - start_time).total_seconds() / 60.0
        split_minutes = elapsed_minutes / len(clean_projects)
        activities = [
            ActivityInput(
                start_time=start_time,
                end_time=end_time,
                duration_minutes=split_minutes,
                project=project,
                notes=notes_by_project.get(project, ""),
                source="manual",
                task=task_values.get(project, ""),
            )
            for project in clean_projects
        ]
        return self.database.create_activities(activities)

    @staticmethod
    def _validate_times(start_time: datetime, end_time: datetime) -> None:
        if end_time <= start_time:
            raise ValueError("End time must be after start time.")
        if start_time.date() != end_time.date():
            raise ValueError("Manual entries must begin and end on the same date.")
