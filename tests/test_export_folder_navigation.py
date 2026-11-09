"""Manual export convenience: show the folder, never disturb background exports."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class ExportFolderNavigationTests(unittest.TestCase):
    def setUp(self) -> None:
        from timecapture.controller import TimeCaptureController

        self.controller_class = TimeCaptureController
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.workbook = Path(self.folder.name) / "Exports" / "TimeCapture.xlsx"

    def _stub(self):
        exporter = MagicMock()
        exporter.weekly_export_path.return_value = self.workbook
        exporter.filtered_export_path.return_value = self.workbook
        exporter.export.return_value = self.workbook
        return SimpleNamespace(
            exporter=exporter,
            config=SimpleNamespace(export_path=self.workbook),
            control_window=object(),
            icon=object(),
            logger=MagicMock(),
            _notify=MagicMock(),
            _open_folder=MagicMock(),
            _open_export_folder_after_manual_export=MagicMock(),
        )

    def test_manual_weekly_export_opens_folder(self) -> None:
        ctl = self._stub()
        ok = self.controller_class._export_week_for_start(ctl, date(2026, 11, 2), silent=False)
        self.assertTrue(ok)
        ctl._open_export_folder_after_manual_export.assert_called_once_with(self.workbook)

    def test_background_weekly_export_does_not_open_folder(self) -> None:
        ctl = self._stub()
        ok = self.controller_class._export_week_for_start(ctl, date(2026, 11, 2), silent=True)
        self.assertTrue(ok)
        ctl._open_export_folder_after_manual_export.assert_not_called()

    def test_filtered_export_opens_folder_after_success(self) -> None:
        from PySide6.QtWidgets import QDialog

        ctl = self._stub()
        with patch("timecapture.controller.ExportDialog") as dialog_type:
            dialog = dialog_type.return_value
            dialog.exec.return_value = QDialog.DialogCode.Accepted
            dialog.selected_range.return_value = (date(2026, 11, 2), date(2026, 11, 6))
            self.controller_class.show_export_dialog(ctl)
        ctl._open_export_folder_after_manual_export.assert_called_once_with(self.workbook)

    def test_explicit_master_export_opens_but_silent_export_does_not(self) -> None:
        ctl = self._stub()
        ok = self.controller_class.export_now(ctl, silent=True)
        self.assertTrue(ok)
        ctl._open_export_folder_after_manual_export.assert_not_called()
        ok = self.controller_class.export_now(ctl, silent=False)
        self.assertTrue(ok)
        ctl._open_export_folder_after_manual_export.assert_called_once_with(self.workbook)

    def test_open_folder_failure_does_not_fail_export(self) -> None:
        ctl = self._stub()
        ctl._open_folder.side_effect = OSError("Explorer unavailable")
        self.controller_class._open_export_folder_after_manual_export(ctl, self.workbook)
        ctl._open_folder.assert_called_once_with(self.workbook.parent)
        ctl.logger.exception.assert_called_once()


if __name__ == "__main__":
    unittest.main()
