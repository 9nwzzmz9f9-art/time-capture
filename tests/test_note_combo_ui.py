from __future__ import annotations

import importlib.util
import os
import unittest
from datetime import datetime, timedelta


PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from timecapture.ui.manual_entry_dialog import ManualEntryDialog
    from timecapture.ui.reminder_dialog import ReminderDialog


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class NoteComboUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_reminder_note_dropdown_is_project_specific_editable_and_blankable(self) -> None:
        dialog = ReminderDialog()
        start = datetime.now().astimezone().replace(second=0, microsecond=0)
        dialog.prepare(
            start,
            start + timedelta(minutes=30),
            ["Project A", "Project B"],
            {},
            1,
            {
                "Project A": ["Reviewed specifications", "Coordination"],
                "Project B": ["Design review"],
            },
        )
        dialog.select_project("Project A")
        combo = dialog._note_edits["Project A"]
        self.assertTrue(combo.isEditable())
        self.assertEqual(
            [combo.itemText(index) for index in range(combo.count())],
            ["Reviewed specifications", "Coordination"],
        )

        combo.setCurrentText("A completely new note")
        self.assertEqual(dialog.notes_by_project()["Project A"], "A completely new note")
        combo.setCurrentText("")
        self.assertEqual(dialog.notes_by_project()["Project A"], "")
        dialog.close()

    def test_manual_entry_uses_selected_date_project_history(self) -> None:
        def history_provider(_activity_date):
            return {
                "Project A": ["Backfilled review"],
                "Project B": ["Design review"],
            }

        dialog = ManualEntryDialog(
            ["Project A", "Project B"],
            note_history_provider=history_provider,
        )
        for index in range(dialog.project_list.count()):
            item = dialog.project_list.item(index)
            if item.text() in {"Project A", "Project B"}:
                item.setCheckState(Qt.CheckState.Checked)

        a_combo = dialog._note_edits["Project A"]
        b_combo = dialog._note_edits["Project B"]
        self.assertEqual([a_combo.itemText(i) for i in range(a_combo.count())], ["Backfilled review"])
        self.assertEqual([b_combo.itemText(i) for i in range(b_combo.count())], ["Design review"])
        dialog.close()


if __name__ == "__main__":
    unittest.main()
