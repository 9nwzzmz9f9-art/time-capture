from __future__ import annotations


def should_open_reminder_on_notification_click(pending_count: int) -> bool:
    """Return True when a notification click should open the activity prompt."""
    return pending_count > 0
