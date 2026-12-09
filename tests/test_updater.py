"""Update check: version parsing, the GitHub tags request, and the in-app notice.

Every request goes through an injected opener; nothing here touches the network.
"""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from timecapture.config import DEFAULT_SETTINGS, ConfigManager
from timecapture.paths import AppPaths
from timecapture.updater import (
    REPOSITORY,
    UPDATE_COMMAND,
    UPDATE_HELP_URL,
    UpdateNotice,
    check_for_update,
    check_is_due,
    is_newer,
    latest_tag,
    notice_for,
    parse_version,
)


PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication, QFrame

    from timecapture.controller import TimeCaptureController
    from timecapture.ui.control_window import ControlWindow
    from timecapture.ui.settings_dialog import SettingsDialog

README = Path(__file__).resolve().parents[1] / "README.md"


def tags_opener(*names: str, requests: list | None = None):
    payload = json.dumps([{"name": name, "commit": {"sha": "0" * 40}} for name in names])

    def opener(request):
        if requests is not None:
            requests.append(request)
        return payload.encode("utf-8")

    return opener


def raising_opener(error: BaseException):
    def opener(_request):
        raise error

    return opener


class ParseVersionTests(unittest.TestCase):
    def test_accepts_plain_and_v_prefixed(self) -> None:
        self.assertEqual(parse_version("1.9.0"), (1, 9, 0))
        self.assertEqual(parse_version("v1.9.0"), (1, 9, 0))
        self.assertEqual(parse_version("1.10.2"), (1, 10, 2))

    def test_compares_numerically(self) -> None:
        self.assertGreater(parse_version("1.10.0"), parse_version("1.9.0"))
        self.assertGreater(parse_version("1.10.2"), parse_version("v1.10.0"))
        self.assertGreater(parse_version("2.0.0"), parse_version("1.99.99"))

    def test_rejects_anything_else(self) -> None:
        for text in ("", "main", "1.9", "abc", "1.9.0.1", "v1.9.0-rc1", "nightly", "x1.9.0"):
            with self.subTest(text=text):
                self.assertIsNone(parse_version(text))
        self.assertIsNone(parse_version(None))  # type: ignore[arg-type]


class IsNewerTests(unittest.TestCase):
    def test_newer_older_equal(self) -> None:
        self.assertTrue(is_newer("1.8.0", "1.9.0"))
        self.assertTrue(is_newer("1.8.0", "v1.8.1"))
        self.assertFalse(is_newer("1.9.0", "1.8.0"))
        self.assertFalse(is_newer("1.9.0", "v1.9.0"))

    def test_double_digit_minor(self) -> None:
        self.assertTrue(is_newer("1.9.0", "1.10.0"))
        self.assertFalse(is_newer("1.10.0", "1.9.0"))

    def test_invalid_is_never_newer(self) -> None:
        self.assertFalse(is_newer("1.8.0", "main"))
        self.assertFalse(is_newer("dev", "1.9.0"))
        self.assertFalse(is_newer("", ""))


class LatestTagTests(unittest.TestCase):
    def test_returns_highest_version_tag(self) -> None:
        requests: list = []
        tag = latest_tag(
            opener=tags_opener("v1.8.0", "v1.10.0", "v1.9.3", "1.2.0", requests=requests)
        )
        self.assertEqual(tag, "v1.10.0")
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(
            request.full_url,
            f"https://api.github.com/repos/{REPOSITORY}/tags?per_page=100",
        )
        self.assertEqual(request.get_header("Accept"), "application/vnd.github+json")
        self.assertTrue(request.get_header("User-agent").startswith("TimeCapture/"))

    def test_ignores_non_version_tags(self) -> None:
        tag = latest_tag(opener=tags_opener("nightly", "v1.9.0", "release-2", "v9", "main"))
        self.assertEqual(tag, "v1.9.0")
        self.assertIsNone(latest_tag(opener=tags_opener("nightly", "latest")))

    def test_empty_list(self) -> None:
        self.assertIsNone(latest_tag(opener=tags_opener()))

    def test_garbage_or_unexpected_json(self) -> None:
        for body in (b"<html>rate limited</html>", b"", b'{"message": "Not Found"}', b"[1, null, \"v2.0.0\"]"):
            with self.subTest(body=body):
                self.assertIsNone(latest_tag(opener=lambda _req, body=body: body))

    def test_network_failures_return_none(self) -> None:
        errors = (
            URLError("offline"),
            socket.timeout("timed out"),
            TimeoutError("timed out"),
            HTTPError("https://api.github.com", 403, "rate limit", None, None),
            OSError("connection reset"),
        )
        for error in errors:
            with self.subTest(error=error):
                self.assertIsNone(latest_tag(opener=raising_opener(error)))


class CheckForUpdateTests(unittest.TestCase):
    def test_returns_newer_version_without_prefix(self) -> None:
        self.assertEqual(
            check_for_update("1.8.0", opener=tags_opener("v1.8.0", "v1.9.0")), "1.9.0"
        )
        self.assertEqual(
            check_for_update("1.9.0", opener=tags_opener("v1.9.0", "v1.10.0")), "1.10.0"
        )

    def test_equal_or_higher_current_gives_none(self) -> None:
        self.assertIsNone(check_for_update("1.9.0", opener=tags_opener("v1.9.0")))
        self.assertIsNone(check_for_update("2.0.0", opener=tags_opener("v1.9.0")))

    def test_failure_gives_none(self) -> None:
        self.assertIsNone(check_for_update("1.8.0", opener=raising_opener(URLError("x"))))


class NoticePolicyTests(unittest.TestCase):
    def test_notice_for_newer_version(self) -> None:
        notice = notice_for("1.8.0", "v1.9.0")
        self.assertEqual(notice, UpdateNotice(latest="1.9.0"))
        self.assertEqual(notice.command, "update_timecapture.bat")
        self.assertIsNone(notice_for("1.9.0", "1.9.0"))
        self.assertIsNone(notice_for("1.8.0", ""))

    def test_dismissed_version_suppressed_but_higher_shown(self) -> None:
        self.assertIsNone(notice_for("1.8.0", "1.9.0", dismissed="1.9.0"))
        self.assertIsNone(notice_for("1.8.0", "1.9.0", dismissed="1.9.1"))
        self.assertEqual(notice_for("1.8.0", "1.9.1", dismissed="1.9.0").latest, "1.9.1")

    def test_check_due_once_per_24_hours(self) -> None:
        now = datetime(2026, 12, 8, 9, 0).astimezone()
        self.assertTrue(check_is_due("", now))
        self.assertTrue(check_is_due("not a date", now))
        self.assertFalse(check_is_due((now - timedelta(hours=23)).isoformat(), now))
        self.assertTrue(check_is_due((now - timedelta(hours=24)).isoformat(), now))
        # A stamp in the future (clock moved back) must not block checks forever.
        self.assertTrue(check_is_due((now + timedelta(days=2)).isoformat(), now))
        # A date-only stamp is read as local midnight.
        self.assertFalse(check_is_due("2026-12-08", now))
        self.assertTrue(check_is_due("2026-12-06", now))


class UpdateSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        self.paths = AppPaths(
            home=home,
            config_dir=home / "Config",
            config_file=home / "Config" / "settings.json",
            logs_dir=home / "Logs",
        )

    def test_defaults(self) -> None:
        self.assertIs(DEFAULT_SETTINGS["check_for_updates"], True)
        config = ConfigManager(self.paths)
        self.assertIs(config.get("check_for_updates"), True)
        self.assertEqual(config.get("update_dismissed_version"), "")
        self.assertEqual(config.get("update_last_checked"), "")

    def test_dismissal_round_trip(self) -> None:
        ConfigManager(self.paths).update({"update_dismissed_version": "1.9.0"})
        reloaded = ConfigManager(self.paths)
        self.assertEqual(reloaded.get("update_dismissed_version"), "1.9.0")
        dismissed = reloaded.get("update_dismissed_version")
        self.assertIsNone(notice_for("1.8.0", "1.9.0", dismissed))
        self.assertIsNotNone(notice_for("1.8.0", "1.10.0", dismissed))


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class UpdateBannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.window = ControlWindow()
        self.addCleanup(self.window.close)

    def test_hidden_by_default_and_takes_no_space(self) -> None:
        self.window.show()
        self.app.processEvents()
        self.assertFalse(self.window.update_banner.isVisible())
        card = self.window.findChild(QFrame, "CheckInCard")
        resting_y = card.y()

        self.window.set_update_notice("1.9.0")
        self.app.processEvents()
        self.assertTrue(self.window.update_banner.isVisible())
        self.assertGreater(card.y(), resting_y)

        self.window.set_update_notice(None)
        self.app.processEvents()
        self.assertFalse(self.window.update_banner.isVisible())
        self.assertEqual(card.y(), resting_y)

    def test_banner_is_one_terse_line(self) -> None:
        self.window.show()
        self.window.set_update_notice("1.10.0")
        self.app.processEvents()
        self.assertEqual(self.window.update_label.text(), "Version 1.10.0 available")
        self.assertFalse(self.window.update_label.wordWrap())
        self.assertEqual(self.window.update_help_button.text(), "How to update")
        self.assertEqual(self.window.update_close_button.text(), "×")
        # Fits the minimum window width without wrapping onto a second line.
        self.window.resize(self.window.minimumWidth(), self.window.height())
        self.app.processEvents()
        banner = self.window.update_banner
        self.assertLessEqual(banner.height(), self.window.update_help_button.height() + 12)
        self.assertGreaterEqual(
            self.window.update_label.width(),
            self.window.update_label.sizeHint().width(),
        )

    def test_close_hides_and_emits_version(self) -> None:
        dismissed: list[str] = []
        self.window.update_dismissed.connect(dismissed.append)
        self.window.show()
        self.window.set_update_notice("1.9.0")
        self.window.update_close_button.click()
        self.assertFalse(self.window.update_banner.isVisible())
        self.assertEqual(dismissed, ["1.9.0"])

    def test_how_to_update_opens_documented_anchor(self) -> None:
        self.assertEqual(
            UPDATE_HELP_URL, "https://github.com/9nwzzmz9f9-art/time-capture#updating"
        )
        with patch("timecapture.ui.control_window.QDesktopServices.openUrl") as open_url:
            self.window.set_update_notice("1.9.0")
            self.window.update_help_button.click()
        open_url.assert_called_once()
        self.assertEqual(open_url.call_args.args[0].toString(), UPDATE_HELP_URL)
        # GitHub derives #updating from a "## Updating" heading.
        lines = README.read_text(encoding="utf-8").splitlines()
        self.assertTrue("## Updating" in lines, "README has no '## Updating' heading")

    def test_settings_dialog_checkbox(self) -> None:
        settings = dict(DEFAULT_SETTINGS)
        dialog = SettingsDialog(settings)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.check_updates.text(), "Check for updates")
        self.assertTrue(dialog.check_updates.isChecked())
        submitted: list[dict] = []
        dialog.settings_submitted.connect(submitted.append)
        dialog.check_updates.setChecked(False)
        dialog._submit()
        self.assertIs(submitted[0]["check_for_updates"], False)

        dialog_off = SettingsDialog({**settings, "check_for_updates": False})
        self.addCleanup(dialog_off.close)
        self.assertFalse(dialog_off.check_updates.isChecked())


if PYSIDE_AVAILABLE:

    class _Harness(QObject):
        """The controller's update-check methods on a minimal QObject 'self'."""

        update_check_finished = Signal(object)

        def __init__(self, config: ConfigManager, window: ControlWindow) -> None:
            super().__init__()
            self.config = config
            self.control_window = window
            self.logger = MagicMock()
            self._notify = MagicMock()
            self._update_opener = None
            self._notified_update_version = None
            for name in (
                "_begin_update_check",
                "_run_update_check",
                "_on_update_check_finished",
                "_show_update_notice",
                "_dismiss_update",
            ):
                setattr(self, name, types.MethodType(getattr(TimeCaptureController, name), self))
            self.update_check_finished.connect(self._on_update_check_finished)
            window.update_dismissed.connect(self._dismiss_update)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class ControllerUpdateCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        self.paths = AppPaths(
            home=home,
            config_dir=home / "Config",
            config_file=home / "Config" / "settings.json",
            logs_dir=home / "Logs",
        )
        self.config = ConfigManager(self.paths)
        self.window = ControlWindow()
        self.addCleanup(self.window.close)
        self.ctl = _Harness(self.config, self.window)
        version = patch("timecapture.controller.__version__", "1.8.0")
        version.start()
        self.addCleanup(version.stop)

    def _wait_for(self, condition, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > deadline:
                self.fail("timed out waiting for the update check")
            self.app.processEvents()
            time.sleep(0.01)

    def test_check_runs_off_the_ui_thread_and_notifies_once(self) -> None:
        threads: dict[str, threading.Thread] = {}

        def opener(request):
            threads["network"] = threading.current_thread()
            return tags_opener("v1.8.0", "v1.9.0")(request)

        self.ctl._update_opener = opener
        self.ctl._notify.side_effect = lambda *_: threads.setdefault(
            "notify", threading.current_thread()
        )
        self.ctl._begin_update_check()
        self._wait_for(lambda: self.ctl._notify.called)

        self.assertIsNot(threads["network"], threading.main_thread())
        self.assertIs(threads["notify"], threading.main_thread())
        title, body = self.ctl._notify.call_args.args[:2]
        self.assertEqual(title, "Update available: 1.9.0")
        self.assertEqual(
            body, f"Double-click {UPDATE_COMMAND} in your Time Capture folder"
        )
        self.assertEqual(self.window.update_label.text(), "Version 1.9.0 available")
        self.assertFalse(self.window.update_banner.isHidden())
        self.assertEqual(self.config.get("update_latest_version"), "1.9.0")
        self.assertFalse(
            check_is_due(self.config.get("update_last_checked"), datetime.now().astimezone())
        )

        # Same version again in this session: banner stays, no second toast.
        self.ctl._on_update_check_finished("v1.9.0")
        self.assertEqual(self.ctl._notify.call_count, 1)

    def test_fresh_stamp_reuses_cached_result_without_network(self) -> None:
        self.config.update(
            {
                "update_last_checked": datetime.now().astimezone().isoformat(),
                "update_latest_version": "1.9.0",
            }
        )
        self.ctl._update_opener = MagicMock(side_effect=AssertionError("network used"))
        self.ctl._begin_update_check()
        self.ctl._update_opener.assert_not_called()
        self.assertFalse(self.window.update_banner.isHidden())
        self.ctl._notify.assert_called_once()

    def test_failed_check_does_not_stamp(self) -> None:
        self.ctl._update_opener = raising_opener(URLError("offline"))
        self.ctl._begin_update_check()
        for worker in threading.enumerate():
            if worker.name == "TimeCaptureUpdateCheck":
                worker.join(5.0)
        for _ in range(5):
            self.app.processEvents()
        self.assertEqual(self.config.get("update_last_checked"), "")
        self.ctl._notify.assert_not_called()
        self.assertTrue(self.window.update_banner.isHidden())

    def test_worker_exception_is_swallowed(self) -> None:
        with patch("timecapture.controller.latest_tag", side_effect=RuntimeError("boom")):
            received: list = []
            self.ctl.update_check_finished.connect(received.append)
            self.ctl._run_update_check(None)
            self.app.processEvents()
        self.ctl.logger.exception.assert_called()
        self.assertEqual(self.config.get("update_last_checked"), "")
        self.ctl._notify.assert_not_called()

    def test_disabled_setting_skips_check(self) -> None:
        self.config.update({"check_for_updates": False})
        self.ctl._update_opener = MagicMock(side_effect=AssertionError("network used"))
        with patch("timecapture.controller.threading.Thread") as thread:
            self.ctl._begin_update_check()
        thread.assert_not_called()
        self.assertTrue(self.window.update_banner.isHidden())

    def test_dismissal_persists_and_only_newer_returns(self) -> None:
        self.ctl._on_update_check_finished("v1.9.0")
        self.assertEqual(self.ctl._notify.call_count, 1)
        self.window.update_close_button.click()
        self.assertTrue(self.window.update_banner.isHidden())
        self.assertEqual(ConfigManager(self.paths).get("update_dismissed_version"), "1.9.0")

        # Next session: same version stays quiet.
        next_session = _Harness(ConfigManager(self.paths), ControlWindow())
        self.addCleanup(next_session.control_window.close)
        next_session._on_update_check_finished("v1.9.0")
        next_session._notify.assert_not_called()
        self.assertTrue(next_session.control_window.update_banner.isHidden())

        # A newer release is announced again.
        next_session._on_update_check_finished("v1.10.0")
        next_session._notify.assert_called_once()
        self.assertEqual(
            next_session.control_window.update_label.text(), "Version 1.10.0 available"
        )

    def test_current_or_older_release_shows_nothing(self) -> None:
        self.ctl._on_update_check_finished("v1.8.0")
        self.ctl._notify.assert_not_called()
        self.assertTrue(self.window.update_banner.isHidden())
        # Still a successful check, so it is stamped.
        self.assertNotEqual(self.config.get("update_last_checked"), "")


class VersionSyncTests(unittest.TestCase):
    def test_pyproject_matches_package_version(self) -> None:
        import tomllib

        from timecapture import __version__

        pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
        with pyproject.open("rb") as handle:
            declared = tomllib.load(handle)["project"]["version"]
        self.assertEqual(
            declared,
            __version__,
            "Bump pyproject.toml and src/timecapture/__init__.py together",
        )
        self.assertIsNotNone(parse_version(__version__))


class NoQtImportTests(unittest.TestCase):
    def test_updater_imports_without_qt(self) -> None:
        import subprocess
        import sys

        code = (
            "import sys; sys.modules['PySide6'] = None; "
            "import timecapture.updater as u; "
            "assert 'PySide6.QtCore' not in sys.modules; print(u.REPOSITORY)"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, env=env
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), REPOSITORY)


if __name__ == "__main__":
    unittest.main()
