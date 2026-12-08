from __future__ import annotations

import importlib.util
import os
import unittest
from datetime import date, datetime, timedelta

PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from timecapture.ui.control_window import ControlWindow
    from timecapture.ui.reminder_dialog import ReminderDialog


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class UiRedesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_state_controls_and_week_tiles(self) -> None:
        window = ControlWindow()
        monday = date(2026, 9, 28)
        window.update_state(
            "running",
            datetime(2026, 9, 28, 12, 47).astimezone(),
            30,
            2,
            7.5,
            {monday: 7.5},
        )
        self.assertEqual(window.status_badge.accessibleName(), "Active")
        self.assertTrue(window.pause_button.isEnabled())
        self.assertFalse(window.start_button.isEnabled())
        self.assertFalse(window.resume_button.isEnabled())
        self.assertTrue(window.review_button.isEnabled())
        self.assertEqual(window.week_day_values[0].text(), "7.5 h")
        self.assertEqual(window.week_day_tiles[0].property("hasHours"), True)
        window.close()

    def test_week_tiles_run_saturday_through_friday(self) -> None:
        from PySide6.QtWidgets import QLabel

        window = ControlWindow()
        saturday = date(2026, 8, 15)
        daily = {saturday + timedelta(days=i): float(i + 1) for i in range(7)}
        window.update_state("idle", None, 30, 0, sum(daily.values()), daily)
        window.show()
        self.app.processEvents()
        tiles = sorted(window.week_day_tiles.values(), key=lambda tile: tile.x())
        names = [tile.findChild(QLabel, "DayName").text() for tile in tiles]
        self.assertEqual(names, ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"])
        hours = [tile.findChild(QLabel, "DayHours").text() for tile in tiles]
        self.assertEqual(hours, [f"{i + 1:.1f} h" for i in range(7)])
        self.assertEqual(window.week_value.text(), "28.0 h")
        window.close()


    def test_main_window_end_day_button_tracks_state_and_emits_signal(self) -> None:
        window = ControlWindow()
        emitted: list[bool] = []
        window.end_day_requested.connect(lambda: emitted.append(True))

        window.update_state("idle", None, 30, 0, 0.0, {})
        self.assertFalse(window.end_day_button.isEnabled())

        window.update_state("running", datetime.now().astimezone(), 30, 0, 0.0, {})
        self.assertTrue(window.end_day_button.isEnabled())
        window.end_day_button.click()
        self.assertEqual(emitted, [True])

        window.update_state("paused", None, 30, 0, 0.0, {})
        self.assertTrue(window.end_day_button.isEnabled())
        window.close()

    def test_reminder_has_real_project_checkboxes_notes_chips_and_skip_remaining(self) -> None:
        dialog = ReminderDialog()
        start = datetime(2026, 9, 28, 12, 17).astimezone()
        dialog.prepare(
            start,
            start + timedelta(minutes=30),
            ["Administration", "Project 02", "Project 03"],
            {"Administration": "drawing review"},
            3,
            {
                "Administration": ["drawing review", "coordination"],
                "Project 02": ["client call"],
            },
        )
        dialog.select_project("Administration")
        self.assertTrue(dialog._project_rows["Administration"].checkbox.isChecked())
        self.assertEqual(dialog.selected_count_label.text(), "1 selected")
        combo = dialog._note_edits["Administration"]
        self.assertTrue(combo.isEditable())
        self.assertEqual(combo.itemText(0), "drawing review")
        self.assertEqual(dialog.skip_remaining_button.text(), "Skip Remaining (3)")
        self.assertFalse(dialog.save_button.text() == "Save & Next")
        dialog.close()

    def test_project_toggle_updates_only_changed_note_block(self) -> None:
        dialog = ReminderDialog()
        start = datetime.now().astimezone().replace(second=0, microsecond=0)
        dialog.prepare(
            start,
            start + timedelta(minutes=30),
            ["Project A", "Project B", "Project C"],
            {},
            1,
            {
                "Project A": ["Review"],
                "Project B": ["Coordination"],
            },
        )
        dialog.select_project("Project A")
        first_combo = dialog._note_edits["Project A"]
        first_combo.setCurrentText("Working note")

        dialog.select_project("Project B")

        self.assertIs(dialog._note_edits["Project A"], first_combo)
        self.assertEqual(dialog._note_edits["Project A"].currentText(), "Working note")
        self.assertIn("Project B", dialog._note_edits)

        dialog._project_rows["Project B"].set_checked(False)
        self.assertIs(dialog._note_edits["Project A"], first_combo)
        self.assertNotIn("Project B", dialog._note_edits)
        dialog.close()

    def test_same_as_last_preserves_per_project_notes(self) -> None:
        dialog = ReminderDialog()
        start = datetime.now().astimezone().replace(second=0, microsecond=0)
        dialog.prepare(
            start,
            start + timedelta(minutes=30),
            ["Project A", "Project B"],
            {"Project A": "Review", "Project B": "Coordination"},
            1,
            {},
        )
        dialog.select_last_projects()
        self.assertEqual(dialog.selected_projects(), ["Project A", "Project B"])
        self.assertEqual(dialog.notes_by_project()["Project A"], "Review")
        self.assertEqual(dialog.notes_by_project()["Project B"], "Coordination")
        dialog.close()


if __name__ == "__main__":
    unittest.main()
