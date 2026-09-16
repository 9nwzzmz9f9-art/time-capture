from __future__ import annotations

import unittest

from timecapture.notification_behavior import should_open_reminder_on_notification_click


class NotificationBehaviorTests(unittest.TestCase):
    def test_pending_interval_opens_reminder(self) -> None:
        self.assertTrue(should_open_reminder_on_notification_click(1))
        self.assertTrue(should_open_reminder_on_notification_click(12))

    def test_no_pending_interval_opens_main_window(self) -> None:
        self.assertFalse(should_open_reminder_on_notification_click(0))


if __name__ == "__main__":
    unittest.main()
