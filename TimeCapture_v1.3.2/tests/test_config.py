from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from timecapture.config import ConfigManager
from timecapture.paths import AppPaths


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


if __name__ == "__main__":
    unittest.main()
