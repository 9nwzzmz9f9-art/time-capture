"""Backups, database recovery and tolerant config/project-list loading at startup."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from timecapture.config import DEFAULT_SETTINGS, ConfigManager
from timecapture.database import DatabaseManager, backup_database, list_backups
from timecapture.models import ActivityInput
from timecapture.paths import AppPaths
from timecapture.projects import PROJECT_LIST_FALLBACK_WARNING, ProjectManager
from timecapture.recovery import StartupOutcome, prepare_database


START = datetime(2026, 8, 10, 9, 0, tzinfo=timezone.utc)


def _add_activity(database: DatabaseManager, project: str) -> None:
    database.create_activities(
        [ActivityInput(START, START + timedelta(minutes=30), 30, project, "")]
    )


def _activity_projects(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("SELECT project FROM activities")]
    finally:
        connection.close()


class TempFolderTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.db_path = self.root / "Database" / "timecapture.db"
        self.backup_dir = self.root / "Backups"


class BackupDatabaseTests(TempFolderTestCase):
    def test_creates_dated_backup_with_the_data(self) -> None:
        database = DatabaseManager(self.db_path)
        _add_activity(database, "Project A")

        path = backup_database(self.db_path, self.backup_dir, today=date(2026, 8, 10))

        self.assertEqual(path, self.backup_dir / "timecapture-2026-08-10.db")
        self.assertEqual(_activity_projects(path), ["Project A"])

    def test_same_day_is_idempotent(self) -> None:
        database = DatabaseManager(self.db_path)
        _add_activity(database, "First")
        day = date(2026, 8, 10)
        backup_database(self.db_path, self.backup_dir, today=day)
        _add_activity(database, "Second")
        backup_database(self.db_path, self.backup_dir, today=day)

        self.assertEqual(
            [p.name for p in self.backup_dir.iterdir()], ["timecapture-2026-08-10.db"]
        )
        # Re-running the same day overwrites that day's file...
        self.assertEqual(
            _activity_projects(self.backup_dir / "timecapture-2026-08-10.db"),
            ["First", "Second"],
        )
        # ...unless the launch path asks to keep an existing one.
        _add_activity(database, "Third")
        backup_database(self.db_path, self.backup_dir, today=day, overwrite=False)
        self.assertEqual(
            len(_activity_projects(self.backup_dir / "timecapture-2026-08-10.db")), 2
        )

    def test_rotation_keeps_newest_fourteen(self) -> None:
        DatabaseManager(self.db_path)
        first = date(2026, 8, 1)
        unrelated = self.backup_dir / "notes.txt"
        self.backup_dir.mkdir(parents=True)
        unrelated.write_text("keep me", encoding="utf-8")
        for offset in range(20):
            backup_database(
                self.db_path, self.backup_dir, today=first + timedelta(days=offset)
            )

        kept = list_backups(self.backup_dir)
        self.assertEqual(len(kept), 14)
        self.assertEqual(kept[0].name, "timecapture-2026-08-20.db")
        self.assertEqual(kept[-1].name, "timecapture-2026-08-07.db")
        self.assertTrue(unrelated.exists())

    def test_backup_of_wal_database_contains_uncheckpointed_rows(self) -> None:
        DatabaseManager(self.db_path)
        writer = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(
                writer.execute("PRAGMA journal_mode = WAL").fetchone()[0], "wal"
            )
            writer.execute("PRAGMA wal_autocheckpoint = 0")
            writer.execute(
                "INSERT INTO projects(name, active, created_at) VALUES (?, 1, ?)",
                ("Only In WAL", START.isoformat()),
            )
            writer.commit()
            wal = self.db_path.with_name(self.db_path.name + "-wal")
            self.assertGreater(wal.stat().st_size, 0)

            path = DatabaseManager(self.db_path).backup_to(
                self.backup_dir / "timecapture-2026-08-10.db"
            )
        finally:
            writer.close()

        backup = sqlite3.connect(path)
        try:
            names = [row[0] for row in backup.execute("SELECT name FROM projects")]
            mode = backup.execute("PRAGMA journal_mode").fetchone()[0]
        finally:
            backup.close()
        self.assertEqual(names, ["Only In WAL"])
        self.assertEqual(mode, "delete")

    def test_missing_database_is_not_created(self) -> None:
        self.assertIsNone(backup_database(self.db_path, self.backup_dir))
        self.assertFalse(self.db_path.exists())


class PrepareDatabaseTests(TempFolderTestCase):
    def _corrupt(self) -> None:
        self.db_path.write_bytes(b"this is not a sqlite database" * 200)

    def test_healthy_database_proceeds_and_takes_todays_backup(self) -> None:
        _add_activity(DatabaseManager(self.db_path), "Project A")
        prompts: list[Path] = []

        result = prepare_database(
            self.db_path, self.backup_dir, prompts.append, today=date(2026, 8, 10)
        )

        self.assertEqual(result.outcome, StartupOutcome.PROCEED)
        self.assertEqual(prompts, [])
        self.assertEqual(result.backup_path, self.backup_dir / "timecapture-2026-08-10.db")
        self.assertEqual(_activity_projects(result.backup_path), ["Project A"])

    def test_first_run_without_database_proceeds(self) -> None:
        result = prepare_database(self.db_path, self.backup_dir)
        self.assertEqual(result.outcome, StartupOutcome.PROCEED)
        self.assertFalse(self.db_path.exists())

    def test_backup_failure_does_not_block_startup(self) -> None:
        DatabaseManager(self.db_path)
        self.backup_dir.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.write_text("a file where the folder should be", encoding="utf-8")
        with self.assertLogs("timecapture", level="ERROR") as logs:
            result = prepare_database(self.db_path, self.backup_dir)
        self.assertEqual(result.outcome, StartupOutcome.PROCEED)
        self.assertIn("backup failed", logs.output[0])

    def test_corrupt_database_with_backup_is_restored_and_damaged_file_kept(self) -> None:
        _add_activity(DatabaseManager(self.db_path), "Backed Up")
        backup_database(self.db_path, self.backup_dir, today=date(2026, 8, 9))
        self._corrupt()
        damaged_bytes = self.db_path.read_bytes()
        prompts: list[Path] = []

        def confirm(backup: Path) -> bool:
            prompts.append(backup)
            return True

        with self.assertLogs("timecapture", level="WARNING"):
            result = prepare_database(self.db_path, self.backup_dir, confirm)

        self.assertEqual(result.outcome, StartupOutcome.RESTORED)
        self.assertEqual(result.outcome, "restored")
        self.assertEqual(prompts, [self.backup_dir / "timecapture-2026-08-09.db"])
        assert result.damaged_path is not None
        self.assertTrue(result.damaged_path.name.startswith("timecapture.db.damaged-"))
        self.assertEqual(result.damaged_path.read_bytes(), damaged_bytes)
        self.assertEqual(_activity_projects(self.db_path), ["Backed Up"])
        DatabaseManager(self.db_path)  # opens normally after the restore

    def test_page_level_corruption_is_detected(self) -> None:
        database = DatabaseManager(self.db_path)
        for index in range(300):
            _add_activity(database, f"Project {index:03d} " + "x" * 200)
        backup_database(self.db_path, self.backup_dir, today=date(2026, 8, 9))
        with sqlite3.connect(self.db_path) as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.close()
        data = bytearray(self.db_path.read_bytes())
        page_size = int.from_bytes(data[16:18], "big")
        data[page_size * 2 : page_size * 6] = b"\xff" * (page_size * 4)
        self.db_path.write_bytes(bytes(data))

        with self.assertLogs("timecapture", level="WARNING") as logs:
            result = prepare_database(self.db_path, self.backup_dir)
        self.assertIn("appears to be damaged", logs.output[0])

        self.assertEqual(result.outcome, StartupOutcome.RESTORED)
        self.assertEqual(len(_activity_projects(self.db_path)), 300)

    def test_declining_restore_leaves_everything_untouched(self) -> None:
        DatabaseManager(self.db_path)
        backup_database(self.db_path, self.backup_dir, today=date(2026, 8, 9))
        self._corrupt()
        damaged_bytes = self.db_path.read_bytes()

        with self.assertLogs("timecapture", level="WARNING"):
            result = prepare_database(
                self.db_path, self.backup_dir, lambda _backup: False
            )

        self.assertEqual(result.outcome, StartupOutcome.DECLINED)
        self.assertEqual(self.db_path.read_bytes(), damaged_bytes)
        self.assertEqual(
            sorted(p.name for p in self.db_path.parent.iterdir()), ["timecapture.db"]
        )

    def test_corrupt_database_without_backup_creates_nothing(self) -> None:
        self.db_path.parent.mkdir(parents=True)
        self._corrupt()
        damaged_bytes = self.db_path.read_bytes()

        with self.assertLogs("timecapture", level="WARNING"):
            result = prepare_database(self.db_path, self.backup_dir, lambda _b: True)

        self.assertEqual(result.outcome, StartupOutcome.NO_BACKUP)
        self.assertEqual(result.outcome, "no_backup")
        self.assertEqual(self.db_path.read_bytes(), damaged_bytes)
        self.assertEqual(
            sorted(p.name for p in self.db_path.parent.iterdir()), ["timecapture.db"]
        )
        self.assertEqual(list_backups(self.backup_dir), [])

    def test_unusable_backups_are_skipped(self) -> None:
        _add_activity(DatabaseManager(self.db_path), "Good")
        backup_database(self.db_path, self.backup_dir, today=date(2026, 8, 8))
        (self.backup_dir / "timecapture-2026-08-09.db").write_bytes(b"garbage" * 100)
        self._corrupt()

        with self.assertLogs("timecapture", level="WARNING"):
            result = prepare_database(self.db_path, self.backup_dir)

        self.assertEqual(result.outcome, StartupOutcome.RESTORED)
        self.assertEqual(result.backup_path, self.backup_dir / "timecapture-2026-08-08.db")
        self.assertEqual(_activity_projects(self.db_path), ["Good"])


class ConfigRecoveryTests(TempFolderTestCase):
    def _paths(self) -> AppPaths:
        return AppPaths(
            home=self.root,
            config_dir=self.root / "Config",
            config_file=self.root / "Config" / "settings.json",
            logs_dir=self.root / "Logs",
        )

    def test_invalid_json_falls_back_to_defaults_and_is_set_aside(self) -> None:
        paths = self._paths()
        paths.config_dir.mkdir(parents=True)
        paths.config_file.write_text('{"reminder_interval_minutes": 45,', encoding="utf-8")

        with self.assertLogs("timecapture", level="WARNING"):
            config = ConfigManager(paths)

        self.assertEqual(config.as_dict(), DEFAULT_SETTINGS)
        bad_files = list(paths.config_dir.glob("settings.json.bad-*"))
        self.assertEqual(len(bad_files), 1)
        self.assertEqual(
            bad_files[0].read_text(encoding="utf-8"), '{"reminder_interval_minutes": 45,'
        )
        self.assertIsNotNone(config.load_warning)
        self.assertIn(bad_files[0].name, config.load_warning)
        # A fresh, valid settings file was written.
        self.assertEqual(
            json.loads(paths.config_file.read_text(encoding="utf-8"))["theme"], "light"
        )

    def test_valid_settings_have_no_warning(self) -> None:
        config = ConfigManager(self._paths())
        self.assertIsNone(config.load_warning)
        self.assertEqual(list(self._paths().config_dir.glob("*.bad-*")), [])


class ProjectListFallbackTests(TempFolderTestCase):
    def test_unreadable_workbook_falls_back_to_database_projects(self) -> None:
        database = DatabaseManager(self.db_path)
        database.synchronize_projects(["Alpha", "beta"])
        database.synchronize_projects(["Alpha"])  # beta now inactive
        workbook = self.root / "ProjectList.xlsx"

        for content in (b"", b"PK\x03\x04truncated"):
            with self.subTest(content=content):
                workbook.write_bytes(content)
                manager = ProjectManager(workbook, database)
                manager.ensure_workbook()
                with self.assertLogs("timecapture", level="WARNING"):
                    self.assertFalse(manager.ensure_tasks_sheet())
                    self.assertEqual(manager.sync_to_database(), ["Alpha", "beta"])
                    self.assertEqual(manager.read_tasks(), {})
                self.assertEqual(manager.read_warning, PROJECT_LIST_FALLBACK_WARNING)
                # The mirror is not rewritten from its own fallback copy...
                self.assertEqual(database.list_projects(), ["Alpha"])
                # ...and the user's file is never replaced.
                self.assertEqual(workbook.read_bytes(), content)

    def test_readable_workbook_clears_warning(self) -> None:
        database = DatabaseManager(self.db_path)
        manager = ProjectManager(self.root / "ProjectList.xlsx", database)
        manager.ensure_workbook()
        manager.add_project("Gamma")
        self.assertEqual(manager.sync_to_database(), ["Gamma"])
        self.assertIsNone(manager.read_warning)


if __name__ == "__main__":
    unittest.main()
