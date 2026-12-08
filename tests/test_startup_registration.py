"""Start with Windows: hidden launcher, Run value, and visible failures."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from timecapture import startup


class _FakeWinreg(types.ModuleType):
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self, fail: Exception | None = None) -> None:
        super().__init__("winreg")
        self.values: dict[str, str] = {}
        self.fail = fail

    def OpenKey(self, root, path, reserved, access):
        if self.fail is not None:
            raise self.fail
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


class StartupRegistrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name).resolve()
        self.winreg = _FakeWinreg()
        patches = [
            patch.dict(sys.modules, {"winreg": self.winreg}),
            patch.object(startup, "os", SimpleNamespace(name="nt")),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_source_install_runs_the_batch_file_hidden_through_wscript(self) -> None:
        startup.set_start_with_windows(True, self.home)

        launcher = self.home / "start_timecapture.vbs"
        self.assertEqual(
            self.winreg.values["TimeCapture"], f'wscript.exe "{launcher}"'
        )
        script = launcher.read_text(encoding="utf-16")
        self.assertIn('CreateObject("WScript.Shell")', script)
        self.assertIn(str(self.home / "run_timecapture.bat"), script)
        self.assertTrue(script.rstrip().endswith(", 0, False"))
        self.assertNotIn("cmd.exe", self.winreg.values["TimeCapture"])

    def test_frozen_build_keeps_the_exe_minimized_command(self) -> None:
        exe = self.home / "TimeCapture.exe"
        with patch.object(sys, "frozen", True, create=True), patch.object(
            sys, "executable", str(exe)
        ):
            startup.set_start_with_windows(True, self.home)
        self.assertEqual(self.winreg.values["TimeCapture"], f'"{exe}" --minimized')
        self.assertFalse((self.home / "start_timecapture.vbs").exists())

    def test_disable_removes_value_and_leaves_launcher_untouched(self) -> None:
        startup.set_start_with_windows(True, self.home)
        launcher = self.home / "start_timecapture.vbs"
        before = launcher.stat().st_mtime_ns

        startup.set_start_with_windows(False, self.home)
        startup.set_start_with_windows(False, self.home)  # already absent: no error

        self.assertNotIn("TimeCapture", self.winreg.values)
        self.assertEqual(launcher.stat().st_mtime_ns, before)

    def test_re_enabling_does_not_rewrite_an_unchanged_launcher(self) -> None:
        launcher = startup.write_hidden_launcher(self.home)
        with patch.object(Path, "write_text") as write_text:
            self.assertEqual(startup.write_hidden_launcher(self.home), launcher)
        write_text.assert_not_called()

    def test_registry_failure_raises_to_the_caller(self) -> None:
        self.winreg.fail = PermissionError(5, "Access is denied")
        with self.assertRaises(OSError):
            startup.set_start_with_windows(True, self.home)

    def test_repo_still_ships_the_batch_launcher_with_minimized(self) -> None:
        batch = Path(__file__).resolve().parents[1] / "run_timecapture.bat"
        self.assertTrue(batch.exists())
        self.assertIn("--minimized", batch.read_text())


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires PySide6")
class SaveSettingsStartupFailureTests(unittest.TestCase):
    def setUp(self) -> None:
        from timecapture.controller import TimeCaptureController

        self.cls = TimeCaptureController

    def _stub(self, start_with_windows: bool):
        values = {
            "start_with_windows": start_with_windows,
            "database_location": "db",
            "project_list_location": "projects",
            "export_location": "exports",
        }
        dialog = SimpleNamespace(
            start_windows=MagicMock(), accept=MagicMock()
        )
        ctl = SimpleNamespace(
            config=SimpleNamespace(
                get=lambda key, default=None: values.get(key, default),
                update=MagicMock(),
            ),
            paths=SimpleNamespace(home=Path(".")),
            logger=MagicMock(),
            app=MagicMock(),
            control_window=None,
            _settings_dialog=dialog,
            state="idle",
            _update_ui=MagicMock(),
        )
        ctl._report_start_with_windows_failure = types.MethodType(
            self.cls._report_start_with_windows_failure, ctl
        )
        return ctl, dialog

    def _changes(self, start_with_windows: bool) -> dict:
        return {
            "start_with_windows": start_with_windows,
            "theme": "light",
            "database_location": "db",
            "project_list_location": "projects",
            "export_location": "exports",
        }

    def test_failed_enable_shows_message_resets_checkbox_and_saves_nothing(self) -> None:
        ctl, dialog = self._stub(start_with_windows=False)
        with patch(
            "timecapture.controller.set_start_with_windows",
            side_effect=PermissionError(5, "Access is denied"),
        ), patch("timecapture.controller.QMessageBox") as box:
            self.cls._save_settings(ctl, self._changes(True))

        box.warning.assert_called_once()
        parent, title, text = box.warning.call_args.args
        self.assertIs(parent, dialog)
        self.assertEqual(title, "Start with Windows")
        self.assertIn("could not turn on", text)
        self.assertIn("Access is denied", text)
        dialog.start_windows.setChecked.assert_called_once_with(False)
        ctl.config.update.assert_not_called()
        dialog.accept.assert_not_called()

    def test_unchanged_setting_failure_does_not_block_other_settings(self) -> None:
        ctl, dialog = self._stub(start_with_windows=True)
        with patch(
            "timecapture.controller.set_start_with_windows",
            side_effect=PermissionError(5, "Access is denied"),
        ), patch("timecapture.controller.QMessageBox") as box, patch(
            "timecapture.controller.apply_theme"
        ):
            self.cls._save_settings(ctl, self._changes(True))

        box.warning.assert_not_called()
        ctl.config.update.assert_called_once()
        dialog.accept.assert_called_once()


if __name__ == "__main__":
    unittest.main()
