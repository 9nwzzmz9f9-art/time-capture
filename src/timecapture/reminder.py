from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer, Signal


class ReminderScheduler(QObject):
    due = Signal(object)
    next_due_changed = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self.next_due: datetime | None = None

    def schedule_at(self, due_time: datetime) -> None:
        self._timer.stop()
        self.next_due = due_time
        delay_seconds = max(
            0.05, (due_time - datetime.now().astimezone()).total_seconds()
        )
        self._timer.start(max(1, int(delay_seconds * 1000)))
        self.next_due_changed.emit(self.next_due)

    def schedule_minutes(self, minutes: int) -> None:
        self.schedule_at(
            datetime.now().astimezone() + timedelta(minutes=max(1, int(minutes)))
        )

    def stop(self) -> None:
        self._timer.stop()
        self.next_due = None
        self.next_due_changed.emit(None)

    def _on_timeout(self) -> None:
        scheduled_due = self.next_due
        self.next_due = None
        self.next_due_changed.emit(None)
        self.due.emit(scheduled_due)
