from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from timecapture.database import DatabaseManager
from timecapture.models import ActivityInput


class DatabaseV12Tests(unittest.TestCase):
    def test_current_workweek_hours_excludes_previous_friday_and_weekend(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            tz = timezone(timedelta(hours=-4))

            def add(day: int, hours: float, label: str) -> None:
                start = datetime(2026, 8, day, 9, 0, tzinfo=tz)
                end = start + timedelta(hours=hours)
                database.create_activities(
                    [
                        ActivityInput(
                            start_time=start,
                            end_time=end,
                            duration_minutes=hours * 60,
                            project=label,
                            notes="",
                        )
                    ]
                )

            add(7, 8.0, "Previous Friday")
            add(10, 8.0, "Monday")
            add(11, 7.5, "Tuesday")
            add(12, 8.5, "Wednesday")
            add(13, 6.0, "Thursday")
            add(15, 4.0, "Saturday")

            total = database.current_workweek_hours(datetime(2026, 8, 13).date())
            self.assertAlmostEqual(total, 30.0)

    def test_current_workweek_daily_hours_returns_monday_through_friday(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            tz = timezone(timedelta(hours=-4))

            def add(day: int, hours: float, label: str) -> None:
                start = datetime(2026, 8, day, 9, 0, tzinfo=tz)
                end = start + timedelta(hours=hours)
                database.create_activities(
                    [
                        ActivityInput(
                            start_time=start,
                            end_time=end,
                            duration_minutes=hours * 60,
                            project=label,
                            notes="",
                        )
                    ]
                )

            add(10, 8.0, "Monday")
            add(11, 7.5, "Tuesday")
            add(13, 6.25, "Thursday")
            add(15, 4.0, "Saturday")

            daily = database.current_workweek_daily_hours(
                datetime(2026, 8, 13).date()
            )
            monday = datetime(2026, 8, 10).date()
            self.assertEqual(list(daily), [monday + timedelta(days=i) for i in range(5)])
            self.assertAlmostEqual(daily[monday], 8.0)
            self.assertAlmostEqual(daily[monday + timedelta(days=1)], 7.5)
            self.assertAlmostEqual(daily[monday + timedelta(days=2)], 0.0)
            self.assertAlmostEqual(daily[monday + timedelta(days=3)], 6.25)
            self.assertAlmostEqual(daily[monday + timedelta(days=4)], 0.0)
            self.assertAlmostEqual(sum(daily.values()), 21.75)

    def test_last_activity_context_returns_projects_and_notes_from_same_save(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            database = DatabaseManager(Path(folder) / "test.db")
            tz = timezone(timedelta(hours=-4))
            start = datetime(2026, 8, 13, 14, 0, tzinfo=tz)
            end = start + timedelta(minutes=30)

            database.create_activities(
                [
                    ActivityInput(start, end, 15, "Project A", "Proposal review"),
                    ActivityInput(start, end, 15, "Project B", "Proposal review"),
                ]
            )

            projects, notes = database.last_activity_context()
            self.assertEqual(projects, ["Project A", "Project B"])
            self.assertEqual(notes, "Proposal review")


if __name__ == "__main__":
    unittest.main()
