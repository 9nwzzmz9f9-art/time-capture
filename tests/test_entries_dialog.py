"""Logged entries dialog, driven offscreen against a seeded database."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import types
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from timecapture.database import DatabaseManager
from timecapture.models import ActivityInput

PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QDate, QSize
    from PySide6.QtWidgets import QApplication

    from timecapture.ui.entries_dialog import EntriesDialog, EntryEditDialog
    from timecapture.ui.layout_util import fit_dialog_size

MONDAY = date(2026, 12, 7)


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute).astimezone()


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class EntriesDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.database = DatabaseManager(Path(folder.name) / "test.db")
        # Manual hour, then one 30-minute interval split across two projects.
        self.database.create_activities(
            [ActivityInput(at(MONDAY, 8), at(MONDAY, 9), 60.0, "Alpha", "typed", "manual")]
        )
        self.interval_id = self.database.create_capture_interval(
            at(MONDAY, 9), at(MONDAY, 9, 30)
        )
        self.database.create_activities_for_interval(
            self.interval_id,
            [
                ActivityInput(at(MONDAY, 9), at(MONDAY, 9, 30), 15.0, "Alpha", "a"),
                ActivityInput(at(MONDAY, 9), at(MONDAY, 9, 30), 15.0, "Beta", "b"),
            ],
        )
        # Previous week: outside the default range.
        self.database.create_activities(
            [ActivityInput(at(date(2026, 12, 1), 9), at(date(2026, 12, 1), 10), 60.0, "Old")]
        )

    def _dialog(self) -> EntriesDialog:
        dialog = EntriesDialog(
            self.database,
            ["Alpha", "Beta", "Gamma"],
            project_tasks={"Gamma": ["Design", "Build"]},
            note_history_provider=self.database.note_history_by_project_task,
            reference_date=MONDAY,
        )
        self.addCleanup(dialog.close)
        return dialog

    def _cell(self, dialog: EntriesDialog, row: int, column: str) -> str:
        return dialog.table.item(row, dialog.COLUMNS.index(column)).text()

    def test_lists_this_saturday_to_friday_week_sorted_by_start(self) -> None:
        dialog = self._dialog()
        self.assertEqual(dialog.selected_range(), (date(2026, 12, 5), date(2026, 12, 11)))
        self.assertEqual(dialog.table.rowCount(), 3)
        self.assertEqual(dialog.table.columnCount(), 8)
        self.assertEqual(
            [self._cell(dialog, row, "Start") for row in range(3)],
            ["8:00 AM", "9:00 AM", "9:00 AM"],
        )
        self.assertEqual(self._cell(dialog, 0, "Hours"), "1.00")
        self.assertEqual(self._cell(dialog, 0, "Source"), "Manual")
        self.assertEqual(self._cell(dialog, 1, "Source"), "Automatic")
        self.assertFalse(dialog.edit_button.isEnabled())
        self.assertFalse(dialog.delete_button.isEnabled())
        self.assertTrue(dialog.close_button.isDefault())

    def test_date_range_and_this_week_reset(self) -> None:
        dialog = self._dialog()
        dialog.from_edit.setDate(QDate(2026, 11, 28))
        self.assertEqual(dialog.table.rowCount(), 4)
        dialog.reset_to_this_week()
        self.assertEqual(dialog.table.rowCount(), 3)

    def test_delete_removes_the_selected_manual_row(self) -> None:
        dialog = self._dialog()
        dialog.table.selectRow(0)
        prompts: list[tuple[str, str]] = []
        with patch.object(
            dialog,
            "_ask_delete_confirmation",
            side_effect=lambda text, info: prompts.append((text, info)) or True,
        ):
            dialog.delete_button.click()
        self.assertEqual(dialog.table.rowCount(), 2)
        self.assertEqual(
            [self._cell(dialog, row, "Project") for row in range(2)], ["Alpha", "Beta"]
        )
        self.assertEqual(self._cell(dialog, 0, "Source"), "Automatic")
        self.assertEqual(dialog.status_label.text(), "1 entry deleted")
        self.assertNotIn("Pending review", prompts[0][1])
        self.assertTrue(dialog.changed)

    def test_deleting_an_interval_row_warns_and_reopens_the_interval(self) -> None:
        dialog = self._dialog()
        dialog.table.selectRow(2)
        prompts: list[tuple[str, str]] = []
        with patch.object(
            dialog,
            "_ask_delete_confirmation",
            side_effect=lambda text, info: prompts.append((text, info)) or True,
        ):
            dialog.delete_button.click()
        text, info = prompts[0]
        self.assertEqual(text, "Delete 2 entries?")
        self.assertIn("all 2 will be deleted", info)
        self.assertIn("Pending review", info)
        self.assertEqual(dialog.table.rowCount(), 1)
        self.assertEqual(
            dialog.status_label.text(), "2 entries deleted; 1 interval returned to review"
        )
        self.assertEqual(self.database.oldest_pending_interval().id, self.interval_id)

    def test_cancelled_delete_changes_nothing(self) -> None:
        dialog = self._dialog()
        dialog.table.selectRow(0)
        with patch.object(dialog, "_ask_delete_confirmation", return_value=False):
            dialog.delete_button.click()
        self.assertEqual(dialog.table.rowCount(), 3)
        self.assertFalse(dialog.changed)

    def test_edit_updates_the_row_and_status(self) -> None:
        dialog = self._dialog()
        dialog.table.selectRow(1)
        record = dialog.selected_record()
        logged: list[str] = []
        dialog.entry_changed.connect(logged.append)
        self.assertTrue(dialog.apply_edit(record, "Gamma", "Design", "fixed"))
        self.assertEqual(dialog.status_label.text(), "Entry updated")
        self.assertEqual(dialog.selected_record().id, record.id)
        row = dialog.table.currentRow()
        self.assertEqual(self._cell(dialog, row, "Project"), "Gamma")
        self.assertEqual(self._cell(dialog, row, "Task"), "Design")
        self.assertEqual(self._cell(dialog, row, "Start"), "9:00 AM")
        self.assertEqual(len(logged), 1)
        self.assertTrue(dialog.changed)

    def test_unchanged_edit_is_not_a_change(self) -> None:
        dialog = self._dialog()
        dialog.table.selectRow(0)
        record = dialog.selected_record()
        self.assertFalse(dialog.apply_edit(record, record.project, record.task, record.notes))
        self.assertFalse(dialog.changed)

    def test_edit_dialog_fields(self) -> None:
        record = self.database.list_activities(MONDAY, MONDAY)[1]
        edit = EntryEditDialog(
            record,
            ["Alpha", "Beta", "Gamma"],
            {"Gamma": ["Design", "Build"]},
            self.database.note_history_by_project_task(MONDAY),
        )
        self.addCleanup(edit.close)
        self.assertEqual((edit.project(), edit.task(), edit.notes()), ("Alpha", "", "a"))
        self.assertEqual(edit.task_combo.count(), 1)  # "(No task)" only
        # The current project/task's notes come first, then the rest of the day.
        notes = [edit.notes_combo.itemText(i) for i in range(edit.notes_combo.count())]
        self.assertEqual(notes[0], "a")
        self.assertIn("typed", notes)
        edit.project_combo.setCurrentText("gamma")
        self.assertEqual(edit.project(), "Gamma")
        self.assertEqual(
            [edit.task_combo.itemText(i) for i in range(edit.task_combo.count())],
            ["(No task)", "Design", "Build"],
        )
        self.assertEqual(edit.notes(), "a")

    def test_fits_a_1366x768_screen_at_125_percent(self) -> None:
        size = fit_dialog_size(
            EntriesDialog.PREFERRED_SIZE, EntriesDialog.MINIMUM_SIZE, QSize(1093, 566)
        )
        self.assertLessEqual(size.width(), 1093)
        self.assertLessEqual(size.height(), 566)
        dialog = self._dialog()
        dialog.resize(EntriesDialog.MINIMUM_SIZE)
        self.assertLessEqual(dialog.layout().minimumSize().height(), 400)


class _Config:
    def __init__(self, auto_export: bool = True) -> None:
        self.values = {"auto_export": auto_export}

    def get(self, key, default=None):
        return self.values.get(key, default)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class ShowEntriesControllerTests(unittest.TestCase):
    """show_entries on a stub controller; the dialog itself is mocked."""

    def _stub(self, changed: bool):
        from timecapture.controller import TimeCaptureController

        ctl = SimpleNamespace(
            database=MagicMock(),
            project_names=["Alpha"],
            project_tasks={},
            control_window=None,
            icon=None,
            logger=MagicMock(),
            config=_Config(),
            _entries_dialog=None,
            _reminder_dialog=None,
            _notify=MagicMock(),
            _update_ui=MagicMock(),
            export_now=MagicMock(return_value=True),
        )
        ctl._refresh_reminder_after_entry_changes = types.MethodType(
            TimeCaptureController._refresh_reminder_after_entry_changes, ctl
        )
        dialog = MagicMock()
        dialog.changed = changed
        return TimeCaptureController, ctl, dialog

    def test_changes_refresh_ui_and_re_export(self) -> None:
        cls, ctl, dialog = self._stub(changed=True)
        with patch("timecapture.controller.EntriesDialog", return_value=dialog):
            cls.show_entries(ctl)
        dialog.exec.assert_called_once()
        ctl._update_ui.assert_called_once()
        ctl.export_now.assert_called_once_with(silent=True)
        self.assertIsNone(ctl._entries_dialog)

    def test_no_changes_skip_export(self) -> None:
        cls, ctl, dialog = self._stub(changed=False)
        with patch("timecapture.controller.EntriesDialog", return_value=dialog):
            cls.show_entries(ctl)
        ctl._update_ui.assert_called_once()
        ctl.export_now.assert_not_called()


if __name__ == "__main__":
    unittest.main()
