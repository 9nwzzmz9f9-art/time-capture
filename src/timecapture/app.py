from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from timecapture.config import ConfigManager
from timecapture.controller import TimeCaptureController
from timecapture.logging_setup import configure_logging, install_exception_hook
from timecapture.paths import AppPaths
from timecapture.recovery import StartupOutcome, prepare_database


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--minimized", action="store_true")
    return parser.parse_known_args(argv)[0]


def acquire_single_instance_lock(path: Path) -> QLockFile | None:
    """Lock path for this process; None when another live instance holds it."""
    lock = QLockFile(str(path))
    # 0 disables age-based stealing: the OS file handle already stops a second
    # instance, while stealing an old lock from a live instance is the risk.
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return None
    return lock


def main() -> int:
    args = parse_args(sys.argv[1:])
    paths = AppPaths.discover()
    paths.ensure_runtime_folders()
    logger = configure_logging(paths.logs_dir)
    install_exception_hook(paths.logs_dir, logger)

    app = QApplication(sys.argv)
    app.setApplicationName("Time Capture")
    app.setOrganizationName("Time Capture")
    app.setQuitOnLastWindowClosed(False)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(
            None,
            "Time Capture",
            "A Windows system tray is required to run Time Capture.",
        )
        return 1

    lock = acquire_single_instance_lock(paths.home / ".timecapture.lock")
    if lock is None:
        QMessageBox.information(
            None,
            "Time Capture",
            "Time Capture is already running. Check the system tray.",
        )
        return 0

    try:
        config = ConfigManager(paths)
        if not _prepare_database(config.database_path, paths.backups_dir, logger):
            return 1
        controller = TimeCaptureController(app, paths, config, logger)
        # Queue the in-progress block on every exit path: tray Exit, normal quit,
        # and Windows logoff/shutdown (commitDataRequest is delivered before the
        # session ends; aboutToQuit alone may not run before the process is killed).
        app.aboutToQuit.connect(controller.handle_about_to_quit)
        app.commitDataRequest.connect(controller.handle_commit_data_request)
        controller.launch(force_minimized=args.minimized)
        app._timecapture_controller = controller  # type: ignore[attr-defined]
        app._timecapture_lock = lock  # type: ignore[attr-defined]
        return app.exec()
    except Exception as exc:
        logger.exception("Application startup failed")
        QMessageBox.critical(
            None,
            "Time Capture Startup Error",
            f"Time Capture could not start.\n\n{exc}\n\n"
            f"See {paths.logs_dir / 'timecapture.log'} for details.",
        )
        return 1


def _prepare_database(db_path: Path, backup_dir: Path, logger) -> bool:
    """Back up / integrity-check the database; return False if startup must stop."""

    def confirm_restore(backup: Path) -> bool:
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Time Capture — Database Problem")
        box.setText("The Time Capture database appears to be damaged and cannot be opened.")
        box.setInformativeText(
            f"Database:\n{db_path}\n\n"
            f"Latest backup:\n{backup}\n\n"
            "Restoring replaces the database with this backup. Time logged after "
            "the backup was taken will not be in the restored copy. The damaged "
            f"file is kept next to it as {db_path.name}.damaged-<date-time>."
        )
        restore = box.addButton(
            "Restore the latest backup", QMessageBox.ButtonRole.AcceptRole
        )
        quit_button = box.addButton("Quit", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(quit_button)
        box.exec()
        return box.clickedButton() == restore

    result = prepare_database(db_path, backup_dir, confirm_restore, logger=logger)
    if result.outcome == StartupOutcome.RESTORED:
        QMessageBox.information(
            None,
            "Time Capture — Database Restored",
            f"The database was restored from {result.backup_path.name}.\n\n"
            "Any time logged after that backup is not in the restored copy.\n\n"
            f"The damaged file was kept at:\n{result.damaged_path}",
        )
        return True
    if result.outcome == StartupOutcome.NO_BACKUP:
        QMessageBox.critical(
            None,
            "Time Capture — Database Problem",
            "The Time Capture database appears to be damaged, and no backup was "
            "found to restore.\n\n"
            f"Damaged database (left exactly where it is, nothing deleted or "
            f"replaced):\n{db_path}\n\n"
            f"Backups folder checked:\n{backup_dir}\n\n"
            "Copy the damaged file somewhere safe before trying any repair tool. "
            "Time Capture will now close.",
        )
        return False
    if result.outcome == StartupOutcome.DECLINED:
        return False
    return True
