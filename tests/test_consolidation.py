from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from timecapture.consolidation import ActivityConsolidator
from timecapture.database import DatabaseManager
from timecapture.models import ActivityInput


class ConsolidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.database = DatabaseManager(Path(self.temp.name) / "timecapture.db")
        self.tz = timezone.utc
        self.engine = ActivityConsolidator(self.database)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _logged_interval(
        self,
        start: datetime,
        projects: list[tuple[str, str]],
        minutes: int = 30,
    ) -> int:
        end = start + timedelta(minutes=minutes)
        interval_id = self.database.create_capture_interval(start, end)
        split = minutes / len(projects)
        self.database.create_activities_for_interval(
            interval_id,
            [
                ActivityInput(start, end, split, project, note)
                for project, note in projects
            ],
        )
        return interval_id

    def test_blank_note_inherits_only_from_immediately_preceding_interval(self) -> None:
        start = datetime(2026, 9, 21, 8, 0, tzinfo=self.tz)
        self._logged_interval(start, [("Project Alpha", "Reviewed specifications")])
        self._logged_interval(start + timedelta(minutes=30), [("Project Alpha", "")])
        self._logged_interval(start + timedelta(minutes=60), [("Project Alpha", "")])
        self._logged_interval(
            start + timedelta(minutes=90), [("Project Beta", "Design review")]
        )
        self._logged_interval(start + timedelta(minutes=120), [("Project Alpha", "")])

        resolved = self.engine.resolved_activities(start.date(), start.date())
        project_alpha = [item for item in resolved if item.project == "Project Alpha"]
        self.assertEqual(
            [item.effective_note for item in project_alpha],
            [
                "Reviewed specifications",
                "Reviewed specifications",
                "Reviewed specifications",
                "",
            ],
        )

        entries = self.engine.consolidate(start.date(), start.date())
        reviewed = next(
            item
            for item in entries
            if item.project == "Project Alpha" and item.note == "Reviewed specifications"
        )
        no_note = next(
            item for item in entries if item.project == "Project Alpha" and item.note == ""
        )
        self.assertAlmostEqual(reviewed.hours, 1.5)
        self.assertEqual(len(reviewed.ranges), 1)
        self.assertEqual(reviewed.ranges[0].start_time, start)
        self.assertEqual(reviewed.ranges[0].end_time, start + timedelta(minutes=90))
        self.assertAlmostEqual(no_note.hours, 0.5)

    def test_multi_project_continuation_is_evaluated_independently(self) -> None:
        start = datetime(2026, 9, 21, 9, 0, tzinfo=self.tz)
        self._logged_interval(
            start,
            [("Project Alpha", "Specification review"), ("Project Beta", "Design review")],
        )
        self._logged_interval(
            start + timedelta(minutes=30),
            [("Project Alpha", ""), ("Project Beta", "")],
        )

        resolved = self.engine.resolved_activities(start.date(), start.date())
        second = [item for item in resolved if item.start_time == start + timedelta(minutes=30)]
        context = {item.project: item.effective_note for item in second}
        self.assertEqual(context["Project Alpha"], "Specification review")
        self.assertEqual(context["Project Beta"], "Design review")

    def test_skipped_interval_breaks_continuation(self) -> None:
        start = datetime(2026, 9, 21, 10, 0, tzinfo=self.tz)
        self._logged_interval(start, [("Project Alpha", "Specification review")])
        skipped_id = self.database.create_capture_interval(
            start + timedelta(minutes=30), start + timedelta(minutes=60)
        )
        self.database.skip_capture_interval(skipped_id)
        self._logged_interval(start + timedelta(minutes=60), [("Project Alpha", "")])

        resolved = self.engine.resolved_activities(start.date(), start.date())
        self.assertEqual(resolved[-1].effective_note, "")

    def test_repeated_note_later_in_day_keeps_separate_time_ranges(self) -> None:
        start = datetime(2026, 9, 21, 8, 0, tzinfo=self.tz)
        self._logged_interval(start, [("Project Alpha", "Reviewed specifications")])
        self._logged_interval(start + timedelta(minutes=30), [("Project Alpha", "")])
        self._logged_interval(
            start + timedelta(minutes=60), [("Project Beta", "Design review")]
        )
        self._logged_interval(
            start + timedelta(minutes=90), [("Project Alpha", "Reviewed specifications")]
        )

        entries = self.engine.consolidate(start.date(), start.date())
        reviewed = next(
            item
            for item in entries
            if item.project == "Project Alpha" and item.note == "Reviewed specifications"
        )
        self.assertAlmostEqual(reviewed.hours, 1.5)
        self.assertEqual(len(reviewed.ranges), 2)
        self.assertEqual(
            (reviewed.ranges[0].start_time, reviewed.ranges[0].end_time),
            (start, start + timedelta(minutes=60)),
        )
        self.assertEqual(
            (reviewed.ranges[1].start_time, reviewed.ranges[1].end_time),
            (start + timedelta(minutes=90), start + timedelta(minutes=120)),
        )

    def test_legacy_contiguous_rows_can_continue_but_gap_breaks_chain(self) -> None:
        start = datetime(2026, 9, 21, 13, 0, tzinfo=self.tz)
        self.database.create_activities(
            [
                ActivityInput(start, start + timedelta(minutes=30), 30, "Project Alpha", "Review"),
                ActivityInput(
                    start + timedelta(minutes=30),
                    start + timedelta(minutes=60),
                    30,
                    "Project Alpha",
                    "",
                ),
                ActivityInput(
                    start + timedelta(minutes=90),
                    start + timedelta(minutes=120),
                    30,
                    "Project Alpha",
                    "",
                ),
            ]
        )
        resolved = self.engine.resolved_activities(start.date(), start.date())
        self.assertEqual(
            [item.effective_note for item in resolved], ["Review", "Review", ""]
        )

    def test_latest_context_returns_effective_note_per_project(self) -> None:
        start = datetime(2026, 9, 21, 15, 0, tzinfo=self.tz)
        self._logged_interval(
            start,
            [("Project Alpha", "Specifications"), ("Project Beta", "Design review")],
        )
        self._logged_interval(
            start + timedelta(minutes=30), [("Project Alpha", ""), ("Project Beta", "")]
        )
        self.assertEqual(
            self.engine.latest_context(),
            {"Project Alpha": "Specifications", "Project Beta": "Design review"},
        )

    def test_daily_and_detailed_text_include_totals_and_ranges(self) -> None:
        start = datetime(2026, 9, 21, 8, 0, tzinfo=self.tz)
        self._logged_interval(start, [("Project Alpha", "Reviewed specifications")])
        self._logged_interval(start + timedelta(minutes=30), [("Project Alpha", "")])
        entries = self.engine.consolidate(start.date(), start.date())
        daily = self.engine.format_daily_summary(entries)
        detailed = self.engine.format_detailed_summary(entries)
        self.assertIn("Project Alpha — 1.00 hr", daily)
        self.assertIn("Reviewed specifications — 1.00 hr", daily)
        expected_range = f"{start.astimezone().strftime("%I:%M %p").lstrip("0")}–{(start + timedelta(minutes=60)).astimezone().strftime("%I:%M %p").lstrip("0")}"
        self.assertIn(expected_range, detailed)


if __name__ == "__main__":
    unittest.main()
