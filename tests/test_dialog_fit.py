"""The Add Time dialog sizes itself to fit small laptop screens."""

from __future__ import annotations

import importlib.util
import os
import unittest

PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRect, QSize, Qt
    from PySide6.QtWidgets import QApplication, QPushButton

    from timecapture.ui.layout_util import fit_dialog_size
    from timecapture.ui.manual_entry_dialog import ManualEntryDialog


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class FitDialogSizeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.preferred = QSize(640, 700)
        self.minimum = QSize(480, 400)

    def test_large_screen_gets_the_preferred_size(self) -> None:
        # 1920x1080 at 100% with a 40px taskbar.
        size = fit_dialog_size(self.preferred, self.minimum, QSize(1920, 1040))
        self.assertEqual(size, QSize(640, 700))

    def test_1366x768_at_125_percent_fits_the_available_height(self) -> None:
        # 1366x768 / 1.25 = 1093x614 logical; taskbar leaves about 566 high.
        size = fit_dialog_size(self.preferred, self.minimum, QSize(1093, 566))
        self.assertEqual(size, QSize(640, 526))
        self.assertLessEqual(size.height(), 566)

    def test_1024x600_netbook_screen(self) -> None:
        size = fit_dialog_size(self.preferred, self.minimum, QSize(1024, 560))
        self.assertEqual(size, QSize(640, 520))

    def test_never_below_minimum_on_a_screen_smaller_than_the_minimum(self) -> None:
        size = fit_dialog_size(self.preferred, self.minimum, QSize(500, 380))
        self.assertEqual(size, QSize(480, 400))

    def test_minimum_wins_if_it_exceeds_preferred(self) -> None:
        size = fit_dialog_size(QSize(300, 300), self.minimum, QSize(1920, 1040))
        self.assertEqual(size, QSize(480, 400))


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class ManualEntryDialogFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _dialog(self) -> ManualEntryDialog:
        dialog = ManualEntryDialog(
            [f"Project {index:02d}" for index in range(20)],
            project_tasks={
                "Project 00": [f"Task {n}" for n in range(1, 7)],
                "Project 01": [f"Task {n}" for n in range(1, 7)],
            },
        )
        self.addCleanup(dialog.close)
        return dialog

    def test_minimum_size_is_lowered_and_initial_size_fits_the_screen(self) -> None:
        dialog = self._dialog()
        self.assertEqual(dialog.minimumSize(), QSize(480, 400))
        available = dialog.screen().availableGeometry().size()
        self.assertLessEqual(dialog.height(), max(400, available.height() - 40))
        self.assertLessEqual(dialog.width(), max(480, available.width() - 32))

    def test_buttons_stay_visible_at_minimum_size_with_tasks_selected(self) -> None:
        dialog = self._dialog()
        dialog.resize(480, 400)
        dialog.show()
        dialog.project_list.item(0).setCheckState(Qt.CheckState.Checked)
        dialog.project_list.item(1).setCheckState(Qt.CheckState.Checked)
        self.app.processEvents()

        self.assertEqual(dialog.size(), QSize(480, 400))
        # The layout's own minimum fits inside 400px, so nothing is squashed.
        self.assertLessEqual(dialog.layout().minimumSize().height(), 400)
        dialog_rect = QRect(0, 0, dialog.width(), dialog.height())
        for text in ("Add Time", "Cancel"):
            button = next(
                b for b in dialog.findChildren(QPushButton) if b.text() == text
            )
            with self.subTest(button=text):
                self.assertFalse(dialog.body_scroll.isAncestorOf(button))
                self.assertTrue(button.isVisible())
                top_left = button.mapTo(dialog, button.rect().topLeft())
                self.assertTrue(
                    dialog_rect.contains(QRect(top_left, button.size())),
                    f"{text} button is outside the dialog",
                )
        # The extra task/note rows overflow into the scroll area instead.
        self.assertGreater(dialog.body_scroll.height(), 0)
        self.assertGreater(dialog.body_scroll.verticalScrollBar().maximum(), 0)

    def test_scroll_area_takes_the_extra_height_on_a_large_dialog(self) -> None:
        dialog = self._dialog()
        dialog.resize(480, 400)
        dialog.show()
        self.app.processEvents()
        small_dialog, small_scroll = dialog.height(), dialog.body_scroll.height()
        dialog.resize(640, 700)
        self.app.processEvents()
        # Fonts and platform style decide the exact split, but nearly all the
        # extra height belongs to the scroll area, not the fixed rows.
        dialog_growth = dialog.height() - small_dialog
        self.assertGreaterEqual(dialog_growth, 250)
        self.assertGreaterEqual(
            dialog.body_scroll.height() - small_scroll, 0.9 * dialog_growth
        )


if __name__ == "__main__":
    unittest.main()
