from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication


# Time Capture v1.6 uses a fixed visual theme. The ``theme`` argument is retained
# for configuration/backward compatibility with existing settings files.
APP_QSS = r"""
* {
    font-family: "Segoe UI";
    font-size: 10pt;
    color: #2A2620;
}
QWidget {
    background: #F4EFE3;
    color: #2A2620;
}
QDialog, QMainWindow {
    background: #F4EFE3;
}
QLabel {
    background: transparent;
}
QToolTip {
    background: #FFFDF7;
    color: #2A2620;
    border: 1px solid #CFC4A8;
    padding: 5px 7px;
}

/* Typography */
QLabel#Title {
    font-size: 18pt;
    font-weight: 600;
    color: #2A2620;
}
QLabel#SectionTitle {
    font-size: 11pt;
    font-weight: 600;
    color: #2A2620;
}
QLabel#Subtitle, QLabel#Muted, QLabel#Caption {
    color: #6B6353;
}
QLabel#Caption {
    font-size: 9pt;
}
QLabel#Eyebrow {
    color: #6B6353;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#CheckInTime {
    font-size: 36pt;
    font-weight: 600;
    color: #2A2620;
}
QLabel#WeekTotal {
    font-size: 16pt;
    font-weight: 700;
    color: #0B4C52;
}
QLabel#ProjectName {
    font-weight: 600;
    color: #2A2620;
}

/* Cards */
QFrame#Card, QFrame#CheckInCard, QFrame#WeekCard, QFrame#PaneCard, QFrame#NoteBlock {
    background: #FFFDF7;
    border: 1px solid #DDD3BC;
    border-radius: 14px;
}
QFrame#NoteBlock {
    border-radius: 12px;
}
QFrame#PendingRow {
    background: transparent;
    border: none;
}

/* Status pills */
QLabel#StatusPill {
    padding: 5px 11px;
    border-radius: 12px;
    font-weight: 600;
}
QLabel#StatusPill[status="active"] {
    background: #DDEFE3;
    color: #14532D;
}
QLabel#StatusPill[status="paused"] {
    background: #F4E5C5;
    color: #7A4B12;
}
QLabel#StatusPill[status="idle"] {
    background: #F0EADA;
    color: #6B6353;
}
QLabel#QueuePill {
    padding: 5px 10px;
    border-radius: 12px;
    background: #F0EADA;
    color: #6B6353;
    font-weight: 600;
}

/* Inputs */
QLineEdit, QTextEdit, QSpinBox, QDateEdit, QTimeEdit, QComboBox {
    background: #FFFDF7;
    color: #2A2620;
    border: 1px solid #CFC4A8;
    border-radius: 8px;
    padding: 8px 11px;
    min-height: 26px;
    selection-background-color: #0B5C63;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QDateEdit:focus,
QTimeEdit:focus, QComboBox:focus {
    border: 2px solid #0B5C63;
    padding: 7px 10px;
}
QComboBox::drop-down {
    border: none;
    width: 28px;
}
QComboBox QAbstractItemView {
    background: #FFFDF7;
    color: #2A2620;
    border: 1px solid #CFC4A8;
    selection-background-color: #DCEBEC;
    selection-color: #0B4C52;
    outline: 0;
}

/* Buttons */
QPushButton, QToolButton {
    background: #FFFDF7;
    color: #2A2620;
    border: 1px solid #CFC4A8;
    border-radius: 8px;
    padding: 7px 13px;
    min-height: 28px;
    font-weight: 500;
}
QPushButton:hover, QToolButton:hover {
    background: #F8F3E8;
    border-color: #BFB18E;
}
QPushButton:pressed, QToolButton:pressed {
    background: #F0EADA;
}
QPushButton:focus, QToolButton:focus {
    border: 2px solid #0B5C63;
    padding: 6px 12px;
}
QPushButton:disabled, QToolButton:disabled {
    background: #F0EADA;
    color: #8A806B;
    border: 1px solid #DDD3BC;
}
QPushButton#Primary, QToolButton#Primary {
    background: #0B5C63;
    color: #FFFFFF;
    border: 1px solid #0B5C63;
    font-weight: 600;
}
QPushButton#Primary:hover, QToolButton#Primary:hover {
    background: #084F55;
}
QPushButton#Primary:pressed, QToolButton#Primary:pressed {
    background: #063F44;
}
QPushButton#Primary:disabled, QToolButton#Primary:disabled {
    background: #F0EADA;
    color: #8A806B;
    border: 1px solid #DDD3BC;
}
QPushButton#Secondary, QToolButton#Secondary {
    background: #FFFDF7;
    color: #2A2620;
    border: 1px solid #CFC4A8;
}
QPushButton#Tertiary {
    background: transparent;
    color: #0B4C52;
    border: none;
    text-decoration: underline;
    padding: 7px 5px;
    min-height: 28px;
}
QPushButton#Tertiary:hover {
    color: #0B5C63;
    background: transparent;
}
QPushButton#TertiaryWarning {
    background: transparent;
    color: #8A5429;
    border: none;
    text-decoration: underline;
    padding: 7px 5px;
    min-height: 28px;
}
QPushButton#TertiaryWarning:hover {
    color: #6F401D;
    background: transparent;
}
QToolButton#IconButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 4px;
    font-size: 16pt;
}
QToolButton#IconButton:hover {
    background: #FFFDF7;
    border-color: #DDD3BC;
}
QPushButton#Dashed {
    background: transparent;
    color: #0B4C52;
    border: 1px dashed #B7AA8B;
    border-radius: 8px;
}
QPushButton#Dashed:hover {
    background: #F8F3E8;
}

/* Project rows */
QFrame#ProjectRow {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
}
QFrame#ProjectRow[selected="true"] {
    background: #DCEBEC;
    border: 1px solid #92BFC3;
}
QFrame#ProjectRow:hover {
    background: #F8F3E8;
}
QFrame#ProjectRow[selected="true"]:hover {
    background: #D5E7E8;
}
QCheckBox {
    spacing: 9px;
    background: transparent;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
}
QFrame#ProjectRow[selected="true"] QCheckBox {
    color: #0B4C52;
    font-weight: 600;
}

/* Pending queue navigation */
QPushButton#QueueNav {
    padding: 0px;
    min-height: 22px;
    font-size: 12pt;
    font-weight: 600;
}
QPushButton#QueueNav:focus {
    padding: 0px;
}

/* Today chips */
QPushButton#Chip {
    background: #DCEBEC;
    color: #0B4C52;
    border: 1px solid #92BFC3;
    border-radius: 13px;
    padding: 3px 9px;
    min-height: 20px;
    font-size: 9pt;
    font-weight: 500;
}
QPushButton#Chip:hover {
    background: #CEE2E3;
}

/* Update banner (same palette as the chips) */
QFrame#UpdateBanner {
    background: #DCEBEC;
    border: 1px solid #92BFC3;
    border-radius: 13px;
}
QLabel#BannerText {
    color: #0B4C52;
    font-weight: 600;
}
QFrame#UpdateBanner QPushButton#Tertiary {
    padding: 2px 5px;
    min-height: 20px;
}
QToolButton#BannerClose {
    background: transparent;
    color: #0B4C52;
    border: none;
    padding: 0px;
    min-height: 0px;
    font-size: 12pt;
}
QToolButton#BannerClose:hover {
    background: #CEE2E3;
    border-radius: 8px;
}
QToolButton#BannerClose:focus {
    border: 2px solid #0B5C63;
    border-radius: 8px;
}

/* Week tiles */
QFrame#DayTile {
    background: #F4EFE3;
    border: 1px solid #DDD3BC;
    border-radius: 12px;
}
QFrame#DayTile[hasHours="true"] {
    background: #DCEBEC;
    border-color: #B8D4D6;
}
QLabel#DayName {
    color: #6B6353;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#DayHours {
    color: #6B6353;
    font-size: 10pt;
    font-weight: 600;
}
QFrame#DayTile[hasHours="true"] QLabel#DayName,
QFrame#DayTile[hasHours="true"] QLabel#DayHours {
    color: #0B4C52;
}

/* Scroll areas */
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #CFC4A8;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* Tables */
QTableWidget {
    background: #FFFDF7;
    border: 1px solid #DDD3BC;
    border-radius: 8px;
    gridline-color: #EAE2CF;
    selection-background-color: #DCEBEC;
    selection-color: #0B4C52;
    outline: 0;
}
QHeaderView::section {
    background: #F0EADA;
    color: #6B6353;
    border: none;
    border-bottom: 1px solid #DDD3BC;
    padding: 6px 8px;
    font-weight: 600;
}

QMenu {
    background: #FFFDF7;
    color: #2A2620;
    border: 1px solid #CFC4A8;
    padding: 6px;
}
QMenu::item {
    padding: 8px 30px 8px 12px;
    border-radius: 5px;
}
QMenu::item:selected {
    background: #DCEBEC;
    color: #0B4C52;
}
"""


def apply_theme(app: QApplication, theme: str = "fixed") -> None:
    """Apply Time Capture's fixed cream/teal theme.

    ``theme`` is intentionally ignored so older settings.json files and callers
    remain compatible while v1.6 presents one consistent appearance.
    """
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(APP_QSS)


def make_app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#0B5C63"))
    painter.setPen(QPen(QColor("#0B5C63"), 1))
    painter.drawEllipse(4, 4, 56, 56)
    painter.setBrush(QColor("#ffffff"))
    hand_pen = QPen(QColor("#ffffff"), 4)
    hand_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(hand_pen)
    painter.drawLine(32, 17, 32, 33)
    painter.drawLine(32, 33, 44, 39)
    painter.setPen(QPen(QColor("#ffffff"), 3))
    painter.setBrush(QColor(0, 0, 0, 0))
    painter.drawEllipse(13, 13, 38, 38)
    painter.end()
    return QIcon(pixmap)
