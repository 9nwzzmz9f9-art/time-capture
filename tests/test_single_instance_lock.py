"""The single-instance lock is never stolen from a live instance because of its age.

SLOW: sleeps about 5.5 s, past the old 5000 ms stale-lock time. Set
TIMECAPTURE_SKIP_SLOW_TESTS=1 to skip it during quick local runs.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if PYSIDE_AVAILABLE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QLockFile

    from timecapture.app import acquire_single_instance_lock

OLD_STALE_LOCK_MS = 5000
SKIP_SLOW = os.environ.get("TIMECAPTURE_SKIP_SLOW_TESTS") == "1"


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed in this test environment")
class SingleInstanceLockTests(unittest.TestCase):
    @unittest.skipIf(SKIP_SLOW, "slow test skipped by TIMECAPTURE_SKIP_SLOW_TESTS=1")
    def test_old_lock_held_by_a_live_instance_is_not_stolen(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / ".timecapture.lock"

        first = acquire_single_instance_lock(path)
        self.assertIsNotNone(first)
        self.addCleanup(first.unlock)
        self.assertEqual(first.staleLockTime(), 0)

        time.sleep(OLD_STALE_LOCK_MS / 1000 + 0.5)

        second = QLockFile(str(path))
        second.setStaleLockTime(0)
        self.assertFalse(second.tryLock(0))
        self.assertIsNone(acquire_single_instance_lock(path))

        first.unlock()
        self.assertTrue(second.tryLock(0))
        second.unlock()

    def test_lock_left_by_a_crashed_instance_is_recovered(self) -> None:
        # Disabling age-based staleness must not strand a relaunch after a
        # crash: Qt still treats a lock whose owning process is gone as stale.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / ".timecapture.lock"
        child = (
            "import os, sys\n"
            "from PySide6.QtCore import QLockFile\n"
            "lock = QLockFile(sys.argv[1])\n"
            "lock.setStaleLockTime(0)\n"
            "os._exit(0 if lock.tryLock(0) else 1)\n"
        )
        result = subprocess.run([sys.executable, "-c", child, str(path)], timeout=30)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(path.exists(), "the crashed instance should leave its lock file")

        lock = acquire_single_instance_lock(path)
        self.assertIsNotNone(lock)
        lock.unlock()


if __name__ == "__main__":
    unittest.main()
