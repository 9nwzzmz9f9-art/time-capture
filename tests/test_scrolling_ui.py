"""Regression checks for work-detail visibility and wheel behavior (requires Qt)."""
from __future__ import annotations

import importlib.util
import os
import unittest
from datetime import datetime, timedelta

PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QApplication
    from timecapture.ui.manual_entry_dialog import ManualEntryDialog
    from timecapture.ui.reminder_dialog import ReminderDialog
    from timecapture.ui.scrolling import ScrollSafeComboBox, _forward_wheel_to


class _FakeWheelEvent:
    """Enough of QWheelEvent to verify the routing decisions."""

    def __init__(self, modifier=None):
        self._modifier = modifier
        self.accepted = False
        self.ignored = False

    def modifiers(self):
        return self._modifier if self._modifier is not None else Qt.KeyboardModifier.NoModifier

    def pixelDelta(self):
        return QPoint(0, 0)

    def angleDelta(self):
        return QPoint(0, -120)

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class ScrollingUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_manual_entry_has_single_scroll_region_and_visible_work_fields(self):
        dialog = ManualEntryDialog(
            [f"Project {index:02d}" for index in range(20)],
            project_tasks={"Project 00": ["Task 1", "Task 2", "Task 3"]},
        )
        dialog.resize(560, 520)
        dialog.show()
        self.app.processEvents()
        self.assertIs(dialog.body_scroll.widget(), dialog.body_widget)
        self.assertIs(dialog.notes_widget.parentWidget(), dialog.body_widget)
        self.assertEqual(dialog.project_list.maximumHeight(), 150)

        item = dialog.project_list.item(0)
        item.setCheckState(Qt.CheckState.Checked)
        self.app.processEvents()
        self.assertIn("Project 00", dialog._task_edits)
        self.assertIn("Project 00", dialog._note_edits)
        self.assertIsInstance(dialog._task_edits["Project 00"], ScrollSafeComboBox)
        # A single project's controls may fit on a real Windows machine;
        # scrolling is needed only when the viewport is actually constrained.
        # Force that condition instead of assuming a scrollbar always exists.
        dialog.body_scroll.setFixedHeight(175)
        self.app.processEvents()
        scrollbar = dialog.body_scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        scrollbar.setValue(0)
        dialog.body_scroll.ensureWidgetVisible(dialog._note_edits["Project 00"], 0, 8)
        self.app.processEvents()
        self.assertGreater(scrollbar.value(), 0)
        dialog.close()

    def test_wheel_over_projects_routes_to_work_details_when_scrollable(self):
        dialog = ManualEntryDialog(
            [f"Project {index:02d}" for index in range(20)],
            project_tasks={"Project 00": ["Task 1", "Task 2"]},
        )
        dialog.resize(550, 500)
        dialog.show()
        self.app.processEvents()
        dialog.project_list.item(0).setCheckState(Qt.CheckState.Checked)
        # Explicitly create vertical overflow to test wheel forwarding.
        # With one selected project, the unmodified dialog may not overflow.
        dialog.body_scroll.setFixedHeight(175)
        self.app.processEvents()
        scrollbar = dialog.body_scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        scrollbar.setValue(0)
        event = _FakeWheelEvent()
        self.assertTrue(_forward_wheel_to(dialog.body_scroll, event))
        self.assertTrue(event.accepted)
        self.assertGreater(scrollbar.value(), 0)
        modifier_event = _FakeWheelEvent(Qt.KeyboardModifier.ShiftModifier)
        self.assertFalse(_forward_wheel_to(dialog.body_scroll, modifier_event))
        dialog.close()

    def test_reminder_work_details_are_independent_and_wheel_target_is_notes(self):
        dialog = ReminderDialog()
        start = datetime.now().astimezone().replace(second=0, microsecond=0)
        dialog.prepare(
            start,
            start + timedelta(minutes=30),
            ["Project A", "Project B", "Project C"],
            {},
            1,
            {},
            {"Project A": ["Task 1", "Task 2"]},
        )
        dialog.show()
        dialog.select_project("Project A")
        self.app.processEvents()
        self.assertIs(dialog.project_scroll.wheel_target, dialog.notes_scroll)
        self.assertIn("Project A", dialog._task_edits)
        self.assertIsInstance(dialog._note_edits["Project A"], ScrollSafeComboBox)
        dialog.close()

    def test_closed_task_combo_does_not_change_on_mouse_wheel(self):
        dialog = ManualEntryDialog(
            ["Project A"], project_tasks={"Project A": ["Task 1", "Task 2"]}
        )
        dialog.project_list.item(0).setCheckState(Qt.CheckState.Checked)
        combo = dialog._task_edits["Project A"]
        combo.setCurrentIndex(1)
        event = _FakeWheelEvent()
        combo.wheelEvent(event)
        self.assertTrue(event.ignored)
        self.assertEqual(combo.currentData(), "Task 1")
        dialog.close()


if __name__ == "__main__":
    unittest.main()
