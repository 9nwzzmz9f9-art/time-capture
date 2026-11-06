"""Small scrolling helpers for the project/task/note forms.

The project chooser is a secondary control. When work details overflow, the
wheel should reach those details rather than trapping users in the project
list. Holding Shift keeps normal scrolling inside the project chooser.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QListWidget, QScrollArea


def _forward_wheel_to(target: QScrollArea | None, event) -> bool:
    """Scroll the work-details region if it has vertical overflow."""
    if target is None or (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
        return False
    scrollbar = target.verticalScrollBar()
    if scrollbar.maximum() <= scrollbar.minimum():
        return False
    pixels = event.pixelDelta().y()
    if not pixels:
        wheel_units = event.angleDelta().y() / 120.0
        pixels = wheel_units * max(48, scrollbar.singleStep() * 3)
    if not pixels:
        return False
    scrollbar.setValue(round(scrollbar.value() - pixels))
    event.accept()
    return True


class WorkFirstProjectList(QListWidget):
    """Use the main form's scrollbar first; Shift+wheel browses projects."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.wheel_target: QScrollArea | None = None

    def wheelEvent(self, event) -> None:
        if not _forward_wheel_to(self.wheel_target, event):
            super().wheelEvent(event)


class WorkFirstProjectScroll(QScrollArea):
    """In the two-pane reminder, wheel over projects can scroll work details."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.wheel_target: QScrollArea | None = None

    def wheelEvent(self, event) -> None:
        if not _forward_wheel_to(self.wheel_target, event):
            super().wheelEvent(event)


class ScrollSafeComboBox(QComboBox):
    """Wheel scrolling must not silently change a chosen Task or Note."""

    def wheelEvent(self, event) -> None:
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()  # Let the enclosing scroll area handle it.
