"""Qt-only coverage for optional Exclude Time and save-signal payloads."""
import importlib.util
import os
import unittest
from datetime import datetime, timedelta

HAS_QT = importlib.util.find_spec("PySide6") is not None
if HAS_QT:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from timecapture.ui.reminder_dialog import ReminderDialog


@unittest.skipUnless(HAS_QT, "PySide6 not available")
class ExcludeTimeUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_default_full_interval_and_optional_15_minutes_excluded(self):
        dialog = ReminderDialog()
        start = datetime.now().astimezone().replace(second=0, microsecond=0)
        dialog.prepare(start, start + timedelta(minutes=30), ["Project A"], {}, 1)
        dialog.select_project("Project A")
        self.assertEqual(dialog.excluded_minutes_value(), 0)
        self.assertTrue(dialog.exclude_minutes.isHidden())
        dialog.exclude_checkbox.setChecked(True)
        self.assertEqual(dialog.excluded_minutes_value(), 15)
        self.assertIn("15 min to log", dialog.worked_label.text())
        observed = []
        dialog.save_requested.connect(lambda projects, notes, excluded:
                                      observed.append((projects, notes, excluded)))
        dialog._save()
        self.assertEqual(observed[0][0], ["Project A"])
        self.assertEqual(observed[0][2], 15)
        dialog.close()

    def test_short_interval_disables_exclusion(self):
        dialog = ReminderDialog()
        start = datetime.now().astimezone().replace(second=0, microsecond=0)
        dialog.prepare(start, start + timedelta(seconds=30), ["Project A"], {}, 1)
        self.assertFalse(dialog.exclude_checkbox.isEnabled())
        self.assertEqual(dialog.excluded_minutes_value(), 0)
        dialog.close()

    def test_final_interval_uses_same_exclusion_value(self):
        dialog = ReminderDialog()
        start = datetime.now().astimezone().replace(second=0, microsecond=0)
        dialog.prepare(start, start + timedelta(minutes=30), ["Project A"], {}, 1)
        dialog.select_project("Project A")
        dialog.exclude_checkbox.setChecked(True)
        observed = []
        dialog.save_and_end_day_requested.connect(
            lambda projects, notes, excluded: observed.append(excluded))
        dialog._save_and_end_day()
        self.assertEqual(observed, [15])
        dialog.close()
