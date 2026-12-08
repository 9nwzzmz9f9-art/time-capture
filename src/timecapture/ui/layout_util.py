"""Screen-aware sizing for dialogs that must fit small laptop displays.

A 1366x768 panel at 125% Windows scaling leaves only about 566 logical pixels
of usable height, so dialogs size themselves from the screen they open on
rather than from a fixed preferred size.
"""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QWidget

# Room left around a dialog for its title bar/frame and a little breathing space.
DIALOG_MARGIN = QSize(32, 40)


def fit_dialog_size(
    preferred: QSize,
    minimum: QSize,
    available: QSize,
    margin: QSize = DIALOG_MARGIN,
) -> QSize:
    """Clamp preferred to the available area minus margin, never below minimum."""
    width = max(minimum.width(), min(preferred.width(), available.width() - margin.width()))
    height = max(
        minimum.height(), min(preferred.height(), available.height() - margin.height())
    )
    return QSize(width, height)


def available_screen_size(widget: QWidget, parent: QWidget | None = None) -> QSize | None:
    """Usable size of the screen the dialog will open on.

    A parented dialog opens centred over its parent, so the parent's screen
    wins; otherwise use the screen under the mouse pointer.
    """
    screen = parent.screen() if parent is not None else None
    if screen is None:
        screen = QGuiApplication.screenAt(QCursor.pos())
    if screen is None:
        screen = widget.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return None
    return screen.availableGeometry().size()
