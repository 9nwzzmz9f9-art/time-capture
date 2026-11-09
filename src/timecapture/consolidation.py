from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from timecapture.database import DatabaseManager
from timecapture.models import ActivityRecord, CaptureIntervalRecord


@dataclass(frozen=True)
class TimeRange:
    start_time: datetime
    end_time: datetime
    excluded_minutes: float = 0.0


def range_exclusion_label(time_range: TimeRange) -> str:
    """An excluded duration has no known placement inside the capture window."""
    minutes = time_range.excluded_minutes
    if not minutes:
        return ""
    display = f"{minutes:g}"
    return f" ({display} min excluded)"


@dataclass(frozen=True)
class ResolvedActivity:
    start_time: datetime
    end_time: datetime
    duration_minutes: float
    project: str
    raw_note: str
    effective_note: str
    interval_id: int | None
    source: str = "automatic"
    task: str = ""
    interval_excluded_minutes: float = 0.0


@dataclass(frozen=True)
class ConsolidatedEntry:
    activity_date: date
    project: str
    task: str
    note: str
    duration_minutes: float
    ranges: tuple[TimeRange, ...]

    @property
    def hours(self) -> float:
        return self.duration_minutes / 60.0


@dataclass
class _IntervalNode:
    start_time: datetime
    end_time: datetime
    interval_id: int | None
    activities: list[ActivityRecord]


class ActivityConsolidator:
    """Resolve blank-note continuations and deterministically group activity data."""

    def __init__(self, database: DatabaseManager) -> None:
        self.database = database

    def resolved_activities(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[ResolvedActivity]:
        activities = self.database.list_activities(start_date, end_date)
        intervals = self.database.list_capture_intervals()
        nodes = self._build_nodes(activities, intervals, start_date, end_date)

        resolved: list[ResolvedActivity] = []
        previous_node: _IntervalNode | None = None
        # Continuation is scoped to Project + Task. Projects without configured
        # tasks are represented by an empty task string and therefore preserve
        # the pre-v1.7 project-only behavior.
        previous_effective: dict[tuple[str, str], str] = {}

        for node in nodes:
            same_chain = (
                previous_node is not None
                and previous_node.start_time.date() == node.start_time.date()
                and previous_node.end_time == node.start_time
            )
            current_effective: dict[tuple[str, str], str] = {}

            for activity in sorted(node.activities, key=lambda item: item.id):
                raw_note = activity.notes.strip()
                task = activity.task.strip()
                key = (activity.project.casefold(), task.casefold())
                effective_note = raw_note
                if not raw_note and same_chain and key in previous_effective:
                    effective_note = previous_effective[key]

                current_effective[key] = effective_note
                resolved.append(
                    ResolvedActivity(
                        start_time=activity.start_time,
                        end_time=activity.end_time,
                        duration_minutes=activity.duration_minutes,
                        project=activity.project,
                        raw_note=activity.notes,
                        effective_note=effective_note,
                        interval_id=activity.interval_id,
                        source=activity.source,
                        task=task,
                        interval_excluded_minutes=activity.interval_excluded_minutes,
                    )
                )

            # Every scheduled/observed interval becomes the immediate predecessor.
            # A skipped or pending interval therefore has an empty context and
            # deliberately breaks note continuation.
            previous_node = node
            previous_effective = current_effective

        return sorted(
            resolved,
            key=lambda item: (
                item.start_time,
                item.end_time,
                item.project.casefold(),
                item.task.casefold(),
            ),
        )

    def consolidate(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[ConsolidatedEntry]:
        resolved = self.resolved_activities(start_date, end_date)
        grouped: dict[
            tuple[date, str, str, str], list[ResolvedActivity]
        ] = defaultdict(list)
        for activity in resolved:
            grouped[
                (
                    activity.start_time.date(),
                    activity.project,
                    activity.task,
                    activity.effective_note,
                )
            ].append(activity)

        entries: list[ConsolidatedEntry] = []
        for (activity_date, project, task, note), items in grouped.items():
            minutes = sum(item.duration_minutes for item in items)
            ranges = self._merge_ranges(
                [TimeRange(item.start_time, item.end_time, item.interval_excluded_minutes)
                 for item in items]
            )
            entries.append(
                ConsolidatedEntry(
                    activity_date=activity_date,
                    project=project,
                    task=task,
                    note=note,
                    duration_minutes=minutes,
                    ranges=tuple(ranges),
                )
            )

        return sorted(
            entries,
            key=lambda item: (
                item.activity_date,
                item.project.casefold(),
                item.task.casefold(),
                item.note.casefold(),
            ),
        )

    def latest_context(self) -> dict[str, str]:
        """Backward-compatible effective-note context by project."""
        detailed = self.latest_context_with_tasks()
        return {project: note for project, (_task, note) in detailed.items()}

    def latest_context_with_tasks(self) -> dict[str, tuple[str, str]]:
        """Return Task + effective note for each project in the latest interval."""
        resolved = self.resolved_activities()
        if not resolved:
            return {}
        latest_start = max(item.start_time for item in resolved)
        latest_end = max(
            item.end_time for item in resolved if item.start_time == latest_start
        )
        return {
            item.project: (item.task, item.effective_note)
            for item in resolved
            if item.start_time == latest_start and item.end_time == latest_end
        }

    @staticmethod
    def format_daily_summary(entries: list[ConsolidatedEntry]) -> str:
        if not entries:
            return "No logged activity for this period."

        by_date: dict[date, list[ConsolidatedEntry]] = defaultdict(list)
        for entry in entries:
            by_date[entry.activity_date].append(entry)

        lines: list[str] = []
        for activity_date in sorted(by_date):
            lines.append(activity_date.strftime("%A, %b %d").replace(" 0", " "))
            lines.append("")
            by_project: dict[str, list[ConsolidatedEntry]] = defaultdict(list)
            for entry in by_date[activity_date]:
                by_project[entry.project].append(entry)

            for project in sorted(by_project, key=str.casefold):
                project_entries = by_project[project]
                project_hours = sum(item.duration_minutes for item in project_entries) / 60.0
                lines.append(f"{project} — {project_hours:.2f} hr")

                by_task: dict[str, list[ConsolidatedEntry]] = defaultdict(list)
                for entry in project_entries:
                    by_task[entry.task].append(entry)

                for task in sorted(by_task, key=lambda value: (value == "", value.casefold())):
                    task_entries = by_task[task]
                    if task:
                        task_hours = sum(item.duration_minutes for item in task_entries) / 60.0
                        lines.append(f"  {task} — {task_hours:.2f} hr")
                        prefix = "    - "
                    else:
                        prefix = "  - "
                    for entry in sorted(task_entries, key=lambda item: item.note.casefold()):
                        label = entry.note if entry.note else "(No note)"
                        lines.append(f"{prefix}{label} — {entry.hours:.2f} hr")
                lines.append("")
            lines.append("")

        return "\n".join(lines).rstrip()

    @staticmethod
    def format_detailed_summary(entries: list[ConsolidatedEntry]) -> str:
        if not entries:
            return "No logged activity for this period."

        by_date: dict[date, list[ConsolidatedEntry]] = defaultdict(list)
        for entry in entries:
            by_date[entry.activity_date].append(entry)

        lines: list[str] = []
        for activity_date in sorted(by_date):
            lines.append(activity_date.strftime("%A, %b %d").replace(" 0", " "))
            lines.append("")
            for entry in sorted(
                by_date[activity_date],
                key=lambda item: (
                    item.project.casefold(),
                    item.task.casefold(),
                    item.note.casefold(),
                ),
            ):
                label = entry.note if entry.note else "(No note)"
                if entry.task:
                    heading = (
                        f"{entry.project} — {entry.task} — {label} — {entry.hours:.2f} hr"
                    )
                else:
                    heading = f"{entry.project} — {label} — {entry.hours:.2f} hr"
                lines.append(heading)
                for time_range in entry.ranges:
                    start = time_range.start_time.strftime("%I:%M %p").lstrip("0")
                    end = time_range.end_time.strftime("%I:%M %p").lstrip("0")
                    lines.append(f"  - {start}–{end}{range_exclusion_label(time_range)}")
                lines.append("")
            lines.append("")

        return "\n".join(lines).rstrip()

    @staticmethod
    def _merge_ranges(ranges: list[TimeRange]) -> list[TimeRange]:
        if not ranges:
            return []
        ordered = sorted(ranges, key=lambda item: (item.start_time, item.end_time))
        merged = [ordered[0]]
        for current in ordered[1:]:
            previous = merged[-1]
            if (
                current.start_time == previous.end_time
                and not previous.excluded_minutes
                and not current.excluded_minutes
            ):
                merged[-1] = TimeRange(previous.start_time, current.end_time)
            else:
                merged.append(current)
        return merged

    @staticmethod
    def _build_nodes(
        activities: list[ActivityRecord],
        intervals: list[CaptureIntervalRecord],
        start_date: date | None,
        end_date: date | None,
    ) -> list[_IntervalNode]:
        modern_by_id: dict[int, list[ActivityRecord]] = defaultdict(list)
        legacy_by_range: dict[tuple[datetime, datetime], list[ActivityRecord]] = defaultdict(list)
        for activity in activities:
            if activity.interval_id is None:
                legacy_by_range[(activity.start_time, activity.end_time)].append(activity)
            else:
                modern_by_id[activity.interval_id].append(activity)

        nodes: list[_IntervalNode] = []
        for interval in intervals:
            day = interval.start_time.date()
            if start_date is not None and day < start_date:
                continue
            if end_date is not None and day > end_date:
                continue
            nodes.append(
                _IntervalNode(
                    start_time=interval.start_time,
                    end_time=interval.end_time,
                    interval_id=interval.id,
                    activities=modern_by_id.get(interval.id, []),
                )
            )

        for (start_time, end_time), grouped in legacy_by_range.items():
            nodes.append(
                _IntervalNode(
                    start_time=start_time,
                    end_time=end_time,
                    interval_id=None,
                    activities=grouped,
                )
            )

        return sorted(
            nodes,
            key=lambda item: (
                item.start_time,
                item.end_time,
                -1 if item.interval_id is None else item.interval_id,
            ),
        )
