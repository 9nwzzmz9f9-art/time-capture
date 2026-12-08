from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from datetime import time
from pathlib import Path

from timecapture.config import DEFAULT_SETTINGS, ConfigManager, parse_workday_start
from timecapture.paths import AppPaths


PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTime
    from PySide6.QtWidgets import QApplication

    from timecapture.ui.settings_dialog import SettingsDialog


class ConfigManagerTests(unittest.TestCase):
    def test_defaults_are_created_and_paths_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            paths = AppPaths(
                home=home,
                config_dir=home / "Config",
                config_file=home / "Config" / "settings.json",
                logs_dir=home / "Logs",
            )
            config = ConfigManager(paths)
            self.assertEqual(config.get("reminder_interval_minutes"), 30)
            self.assertTrue(config.get("auto_export_weekly_on_friday"))

            # Windows can expose the same temporary folder through either its
            # long path or an 8.3 short-path alias (for example, USERNA~1).
            # Compare the existing parent directories by file identity rather
            # than comparing their different textual spellings.
            expected_parent = home / "Database"
            self.assertEqual(config.database_path.name, "timecapture.db")
            self.assertTrue(config.database_path.parent.samefile(expected_parent))

            loaded = json.loads(paths.config_file.read_text(encoding="utf-8"))
            self.assertTrue(loaded["launch_minimized"])
            self.assertEqual(loaded["workday_start"], "09:00")


class WorkdayStartTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.paths = AppPaths(
            home=home,
            config_dir=home / "Config",
            config_file=home / "Config" / "settings.json",
            logs_dir=home / "Logs",
        )

    def _load(self, settings: dict) -> ConfigManager:
        self.paths.config_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.config_file.write_text(json.dumps(settings), encoding="utf-8")
        return ConfigManager(self.paths)

    def test_valid_value_is_kept(self) -> None:
        config = self._load({"workday_start": "07:30"})
        self.assertEqual(config.get("workday_start"), "07:30")
        self.assertEqual(parse_workday_start(config.get("workday_start")), time(7, 30))

    def test_bad_value_falls_back_without_losing_other_settings(self) -> None:
        for bad in ("half past nine", "", "25:00", "9:75", None, 930):
            with self.subTest(bad=bad), self.assertLogs("timecapture", level="WARNING"):
                config = self._load(
                    {"workday_start": bad, "reminder_interval_minutes": 45, "auto_export": False}
                )
                self.assertIsNone(config.load_warning)
                self.assertEqual(config.get("workday_start"), "09:00")
                self.assertEqual(config.get("reminder_interval_minutes"), 45)
                self.assertFalse(config.get("auto_export"))
                saved = json.loads(self.paths.config_file.read_text(encoding="utf-8"))
                self.assertEqual(saved["workday_start"], "09:00")
                self.assertEqual(saved["reminder_interval_minutes"], 45)

    def test_missing_value_uses_default(self) -> None:
        config = self._load({"reminder_interval_minutes": 45})
        self.assertEqual(config.get("workday_start"), "09:00")
        self.assertEqual(config.get("reminder_interval_minutes"), 45)

    def test_update_normalizes(self) -> None:
        config = self._load({})
        config.update({"workday_start": "7:05"})
        self.assertEqual(config.get("workday_start"), "07:05")
        with self.assertLogs("timecapture", level="WARNING"):
            config.update({"workday_start": "nope"})
        self.assertEqual(config.get("workday_start"), "09:00")

    def test_parse_workday_start(self) -> None:
        self.assertEqual(parse_workday_start("08:15"), time(8, 15))
        self.assertEqual(parse_workday_start(" 8:15 "), time(8, 15))
        self.assertEqual(parse_workday_start("00:00"), time(0, 0))
        for bad in ("half past nine", "", "24:00", "8", "8:5", None):
            self.assertEqual(parse_workday_start(bad), time(9, 0))


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class SettingsDialogWorkdayStartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_workday_start_round_trips(self) -> None:
        settings = dict(DEFAULT_SETTINGS, workday_start="07:30")
        dialog = SettingsDialog(settings)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.workday_start.time(), QTime(7, 30))
        dialog.workday_start.setTime(QTime(8, 45))
        emitted: list[dict] = []
        dialog.settings_submitted.connect(emitted.append)
        dialog._submit()
        self.assertEqual(emitted[0]["workday_start"], "08:45")


if __name__ == "__main__":
    unittest.main()
