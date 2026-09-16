from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from timecapture.config import ConfigManager
from timecapture.controller import TimeCaptureController
from timecapture.logging_setup import configure_logging, install_exception_hook
from timecapture.paths import AppPaths


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--minimized", action="store_true")
    return parser.parse_known_args(argv)[0]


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

    lock = QLockFile(str(paths.home / ".timecapture.lock"))
    lock.setStaleLockTime(5000)
    if not lock.tryLock(100):
        QMessageBox.information(
            None,
            "Time Capture",
            "Time Capture is already running. Check the system tray.",
        )
        return 0

    try:
        config = ConfigManager(paths)
        controller = TimeCaptureController(app, paths, config, logger)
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
