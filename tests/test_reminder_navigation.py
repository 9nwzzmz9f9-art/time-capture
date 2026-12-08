"""Navigating the pending queue from the reminder dialog, with per-interval drafts."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from timecapture.controller import TimeCaptureController
    from timecapture.database import DatabaseManager
    from timecapture.ui.reminder_dialog import ReminderDialog

START = datetime(2026, 12, 7, 9, 0).astimezone()
PROJECTS = ["Alpha", "Beta"]
TASKS = {"Alpha": ["Design", "Build"]}


class _Config:
    def get(self, key, default=None):
        return {"auto_export": False}.get(key, default)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class ReminderNavigationDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.dialog = ReminderDialog()
        self.addCleanup(self.dialog.close)
        self.navigations: list[int] = []
        self.dialog.navigate_requested.connect(self.navigations.append)

    def _prepare(self, interval_id: int, position: tuple[int, int]) -> None:
        start = START + timedelta(minutes=30 * (interval_id - 1))
        self.dialog.prepare(
            start, start + timedelta(minutes=30), PROJECTS, {}, position[1],
            project_tasks=TASKS, queue_position=position, interval_id=interval_id,
        )

    def test_counter_and_buttons_for_first_middle_last(self) -> None:
        cases = {
            (1, 3): (False, True),
            (2, 3): (True, True),
            (3, 3): (True, False),
            (1, 1): (False, False),
        }
        for position, (prev_enabled, next_enabled) in cases.items():
            with self.subTest(position=position):
                self._prepare(position[0], position)
                self.assertEqual(
                    self.dialog.position_label.text(), f"{position[0]} of {position[1]}"
                )
                self.assertEqual(self.dialog.prev_button.isEnabled(), prev_enabled)
                self.assertEqual(self.dialog.next_button.isEnabled(), next_enabled)

    def test_header_fits_at_minimum_width(self) -> None:
        # 760 px minimum is narrower than 1366x768 @125% (1093 px logical).
        from timecapture.ui.styles import APP_QSS

        self.dialog.setStyleSheet(APP_QSS)
        start = datetime(2026, 12, 30, 10, 30)  # long day name and times
        self.dialog.prepare(
            start, start + timedelta(minutes=30), PROJECTS, {}, 12,
            queue_position=(10, 12), interval_id=10,
        )
        self.dialog.resize(self.dialog.minimumSize())
        self.dialog.show()
        self.app.processEvents()
        label = self.dialog.interval_label
        self.assertGreaterEqual(label.width(), label.sizeHint().width())
        self.assertEqual(self.dialog.position_label.text(), "10 of 12")
        next_right = self.dialog.next_button.mapTo(
            self.dialog, self.dialog.next_button.rect().topRight()
        ).x()
        pill_left = self.dialog.queue_label.mapTo(self.dialog, self.dialog.queue_label.rect().topLeft()).x()
        self.assertLess(next_right, pill_left)
        self.assertLessEqual(self.dialog.next_button.height(), 34)

    def test_copy_is_terse(self) -> None:
        self.assertEqual(self.dialog.prev_button.text(), "‹")
        self.assertEqual(self.dialog.next_button.text(), "›")
        self.assertEqual(self.dialog.prev_button.toolTip(), "Previous pending")
        self.assertEqual(self.dialog.next_button.toolTip(), "Next pending")

    def test_buttons_disabled_while_an_action_is_in_progress(self) -> None:
        self._prepare(2, (2, 3))
        self.dialog.select_project("Beta")
        self.dialog.save_button.click()
        self.assertFalse(self.dialog.prev_button.isEnabled())
        self.assertFalse(self.dialog.next_button.isEnabled())

        self._prepare(2, (2, 3))
        self.assertTrue(self.dialog.prev_button.isEnabled())
        self.dialog._cancel()
        self.assertFalse(self.dialog.prev_button.isEnabled())
        self.assertFalse(self.dialog.next_button.isEnabled())

    def test_clicking_next_and_previous_emits_direction(self) -> None:
        self._prepare(2, (2, 3))
        self.dialog.next_button.click()
        self.dialog.prev_button.click()
        self.assertEqual(self.navigations, [1, -1])

    def _fill_alpha(self) -> None:
        self.dialog.select_project("Alpha")
        self.dialog._task_edits["Alpha"].setCurrentIndex(2)  # "Build"
        self.dialog._note_edits["Alpha"].setCurrentText("Draft A")
        self.dialog.exclude_checkbox.setChecked(True)
        self.dialog.exclude_minutes.setValue(10)

    def _assert_alpha(self) -> None:
        self.assertEqual(self.dialog.selected_projects(), ["Alpha"])
        self.assertEqual(self.dialog.tasks_by_project(), {"Alpha": "Build"})
        self.assertEqual(self.dialog.notes_by_project(), {"Alpha": "Draft A"})
        self.assertTrue(self.dialog.exclude_checkbox.isChecked())
        self.assertEqual(self.dialog.excluded_minutes_value(), 10.0)

    def _assert_beta(self) -> None:
        self.assertEqual(self.dialog.selected_projects(), ["Beta"])
        self.assertEqual(self.dialog.notes_by_project(), {"Beta": "Draft B"})
        self.assertFalse(self.dialog.exclude_checkbox.isChecked())

    def test_drafts_survive_navigation_and_do_not_leak(self) -> None:
        self._prepare(1, (1, 2))
        self._fill_alpha()

        self.dialog.next_button.click()
        self._prepare(2, (2, 2))
        self.assertEqual(self.dialog.selected_projects(), [])
        self.assertEqual(self.dialog.notes_by_project(), {})
        self.assertFalse(self.dialog.exclude_checkbox.isChecked())
        self.dialog.select_project("Beta")
        self.dialog._note_edits["Beta"].setCurrentText("Draft B")

        self.dialog.prev_button.click()
        self._prepare(1, (1, 2))
        self._assert_alpha()

        self.dialog.next_button.click()
        self._prepare(2, (2, 2))
        self._assert_beta()

        self._prepare(1, (1, 2))
        self._assert_alpha()
        self.assertEqual(self.navigations, [1, -1, 1])

    def test_saving_drops_only_that_intervals_draft(self) -> None:
        saved: list[tuple] = []
        self.dialog.save_requested.connect(lambda *args: saved.append(args))
        self._prepare(1, (1, 2))
        self._fill_alpha()
        self._prepare(2, (2, 2))
        self.dialog.select_project("Beta")
        self.dialog._note_edits["Beta"].setCurrentText("Draft B")
        self._prepare(1, (1, 2))

        self.dialog.save_button.click()

        self.assertEqual(saved, [(["Alpha"], {"Alpha": "Draft A"}, 10.0)])
        self.assertNotIn(1, self.dialog._drafts)
        self.assertIn(2, self.dialog._drafts)
        # Re-preparing for the next interval must not resurrect A's draft.
        self._prepare(2, (1, 1))
        self.assertNotIn(1, self.dialog._drafts)
        self._assert_beta()

    def test_skip_drops_the_draft_but_review_later_keeps_it(self) -> None:
        self._prepare(1, (1, 2))
        self._fill_alpha()
        self.dialog._cancel()
        self._prepare(1, (1, 2))
        self._assert_alpha()

        self.dialog._skip()
        self.assertNotIn(1, self.dialog._drafts)

    def test_retain_drafts_prunes_resolved_intervals(self) -> None:
        self._prepare(1, (1, 2))
        self._fill_alpha()
        self._prepare(2, (2, 2))
        self.assertIn(1, self.dialog._drafts)
        self.dialog.retain_drafts([2])
        self.assertNotIn(1, self.dialog._drafts)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class ReminderNavigationControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.cls = TimeCaptureController
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.database = DatabaseManager(Path(folder.name) / "test.db")
        self.database.initialize()
        self.ids = [
            self.database.create_capture_interval(
                START + timedelta(minutes=30 * index),
                START + timedelta(minutes=30 * (index + 1)),
            )
            for index in range(3)
        ]
        dialog = ReminderDialog()
        self.addCleanup(dialog.close)
        self.ctl = SimpleNamespace(
            database=self.database,
            config=_Config(),
            logger=MagicMock(),
            consolidator=MagicMock(latest_context_with_tasks=MagicMock(return_value={})),
            project_names=list(PROJECTS),
            project_tasks={},
            tray=MagicMock(),
            _prompt_timer=MagicMock(),
            _reminder_dialog=dialog,
            _displayed_interval_id=None,
            _update_ui=MagicMock(),
            _close_reminder=MagicMock(),
            _advance_pending_queue=MagicMock(),
            export_now=MagicMock(return_value=True),
            _notify=MagicMock(),
        )
        for name in (
            "show_reminder",
            "_present_interval",
            "_refresh_reminder_queue",
            "_navigate_pending",
            "_refresh_reminder_after_entry_changes",
            "_save_activity",
            "_build_capture_activities",
        ):
            setattr(self.ctl, name, types.MethodType(getattr(self.cls, name), self.ctl))
        self.dialog = dialog
        self.ctl.show_reminder()

    def _counter(self) -> str:
        return self.dialog.position_label.text()

    def _delete_interval(self, interval_id: int) -> None:
        with self.database.connection() as connection:
            connection.execute("DELETE FROM capture_intervals WHERE id = ?", (interval_id,))

    def test_show_reminder_starts_at_the_oldest(self) -> None:
        self.assertEqual(self.ctl._displayed_interval_id, self.ids[0])
        self.assertEqual(self._counter(), "1 of 3")
        self.assertEqual(self.dialog.queue_label.text(), "3 intervals to review")

    def test_navigate_forward_shows_next_interval_and_updates_counter(self) -> None:
        self.ctl._navigate_pending(1)
        self.assertEqual(self.ctl._displayed_interval_id, self.ids[1])
        self.assertEqual(self._counter(), "2 of 3")
        self.assertIn("9:30 AM – 10:00 AM", self.dialog.interval_label.text())
        self.assertTrue(self.dialog.prev_button.isEnabled())

    def test_navigate_back_at_first_stays_put(self) -> None:
        self.ctl._navigate_pending(-1)
        self.assertEqual(self.ctl._displayed_interval_id, self.ids[0])
        self.assertEqual(self._counter(), "1 of 3")
        self.assertFalse(self.dialog.prev_button.isEnabled())

    def test_navigate_after_current_was_deleted_lands_on_a_valid_interval(self) -> None:
        self.ctl._navigate_pending(1)
        self._delete_interval(self.ids[1])

        self.ctl._navigate_pending(1)
        self.assertEqual(self.ctl._displayed_interval_id, self.ids[0])
        self.assertEqual(self._counter(), "1 of 2")
        self.assertEqual(self.dialog.queue_label.text(), "2 intervals to review")

        self._delete_interval(self.ids[0])
        self.ctl._navigate_pending(-1)
        self.assertEqual(self.ctl._displayed_interval_id, self.ids[2])
        self.assertEqual(self._counter(), "1 of 1")
        self.assertFalse(self.dialog.prev_button.isEnabled())
        self.assertFalse(self.dialog.next_button.isEnabled())

    def test_navigate_when_queue_emptied_closes_via_existing_path(self) -> None:
        self.database.skip_all_pending_intervals()
        self.ctl._navigate_pending(1)
        self.ctl._advance_pending_queue.assert_called_once_with()

    def test_entry_changes_repoint_when_shown_interval_is_gone(self) -> None:
        self.dialog.show()
        self.ctl._navigate_pending(1)
        self.ctl._navigate_pending(1)
        self._delete_interval(self.ids[2])

        self.ctl._refresh_reminder_after_entry_changes()

        self.assertEqual(self.ctl._displayed_interval_id, self.ids[0])
        self.assertEqual(self._counter(), "1 of 2")

    def test_entry_changes_keep_a_valid_interval_and_refresh_counter(self) -> None:
        self.dialog.show()
        self.ctl._navigate_pending(1)
        self.database.skip_capture_interval(self.ids[0])

        self.ctl._refresh_reminder_after_entry_changes()

        self.assertEqual(self.ctl._displayed_interval_id, self.ids[1])
        self.assertEqual(self._counter(), "1 of 2")
        self.assertFalse(self.dialog.prev_button.isEnabled())

    def test_save_resolves_the_shown_interval_and_drops_only_its_draft(self) -> None:
        self.dialog.select_project("Alpha")
        self.dialog._note_edits["Alpha"].setCurrentText("Oldest draft")
        self.ctl._navigate_pending(1)
        self.assertIn(self.ids[0], self.dialog._drafts)

        self.dialog.save_requested.connect(lambda *args: self.ctl._save_activity(*args))
        self.dialog.select_project("Beta")
        self.dialog.save_button.click()

        statuses = {i.id: i.status for i in self.database.list_capture_intervals()}
        self.assertEqual(
            statuses,
            {self.ids[0]: "pending", self.ids[1]: "logged", self.ids[2]: "pending"},
        )
        self.ctl._advance_pending_queue.assert_called_once_with()
        self.assertNotIn(self.ids[1], self.dialog._drafts)
        self.assertIn(self.ids[0], self.dialog._drafts)

        # The queue advances to the oldest pending, with its draft restored.
        self.ctl.show_reminder()
        self.assertEqual(self._counter(), "1 of 2")
        self.assertEqual(self.dialog.notes_by_project(), {"Alpha": "Oldest draft"})


if __name__ == "__main__":
    unittest.main()
