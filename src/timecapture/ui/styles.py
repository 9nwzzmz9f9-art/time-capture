from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication


LIGHT_QSS = """
QWidget { background: #f5f7fa; color: #1d2939; }
QDialog, QMainWindow { background: #f5f7fa; }
QLabel#Title { font-size: 24px; font-weight: 650; color: #17324d; }
QLabel#Subtitle { color: #667085; font-size: 12px; }
QLabel#StatusBadge { padding: 5px 10px; border-radius: 10px; background: #e8eef5; color: #24496d; font-weight: 600; }
QLabel#MetricTitle { color: #667085; font-size: 12px; font-weight: 600; }
QLabel#MetricValue { color: #17324d; font-size: 32px; font-weight: 700; }
QFrame#Card { background: white; border: 1px solid #dfe5ec; border-radius: 12px; }
QLineEdit, QTextEdit, QSpinBox, QComboBox, QListWidget {
    background: white; border: 1px solid #cfd7e3; border-radius: 7px; padding: 7px;
    selection-background-color: #2f6fa7;
}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus, QListWidget:focus { border: 1px solid #2f6fa7; }
QPushButton { background: white; border: 1px solid #c8d1dc; border-radius: 7px; padding: 8px 13px; min-height: 18px; }
QPushButton:hover { background: #edf3f8; }
QPushButton:pressed { background: #e2ebf3; }
QPushButton:disabled { color: #98a2b3; background: #f2f4f7; }
QPushButton#Primary { background: #2f6fa7; color: white; border: none; font-weight: 600; }
QPushButton#Primary:hover { background: #285f90; }
QPushButton#Danger { color: #a12626; }
QCheckBox { spacing: 8px; }
QMenu { background: white; border: 1px solid #cfd7e3; padding: 6px; }
QMenu::item { padding: 7px 28px 7px 10px; border-radius: 4px; }
QMenu::item:selected { background: #e9f0f7; }
"""

DARK_QSS = """
QWidget { background: #141a21; color: #e5e7eb; }
QDialog, QMainWindow { background: #141a21; }
QLabel#Title { font-size: 24px; font-weight: 650; color: #f4f7fb; }
QLabel#Subtitle { color: #9aa4b2; font-size: 12px; }
QLabel#StatusBadge { padding: 5px 10px; border-radius: 10px; background: #243447; color: #c9ddf2; font-weight: 600; }
QLabel#MetricTitle { color: #9aa4b2; font-size: 12px; font-weight: 600; }
QLabel#MetricValue { color: #f4f7fb; font-size: 32px; font-weight: 700; }
QFrame#Card { background: #1c242e; border: 1px solid #303a46; border-radius: 12px; }
QLineEdit, QTextEdit, QSpinBox, QComboBox, QListWidget {
    background: #1c242e; color: #f2f4f7; border: 1px solid #3b4654; border-radius: 7px; padding: 7px;
    selection-background-color: #3978ae;
}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus, QListWidget:focus { border: 1px solid #5b9bd5; }
QPushButton { background: #202a35; color: #f2f4f7; border: 1px solid #3b4654; border-radius: 7px; padding: 8px 13px; min-height: 18px; }
QPushButton:hover { background: #293542; }
QPushButton:pressed { background: #334252; }
QPushButton:disabled { color: #667085; background: #1a222b; }
QPushButton#Primary { background: #3978ae; color: white; border: none; font-weight: 600; }
QPushButton#Primary:hover { background: #4b8bc2; }
QPushButton#Danger { color: #ffb4b4; }
QMenu { background: #1c242e; color: #f2f4f7; border: 1px solid #3b4654; padding: 6px; }
QMenu::item { padding: 7px 28px 7px 10px; border-radius: 4px; }
QMenu::item:selected { background: #2a3948; }
"""


def apply_theme(app: QApplication, theme: str) -> None:
    app.setStyle("Fusion")
    font = QFont("Segoe UI", 10)
    app.setFont(font)
    if theme == "dark":
        app.setStyleSheet(DARK_QSS)
    elif theme == "light":
        app.setStyleSheet(LIGHT_QSS)
    else:
        app.setStyleSheet("")


def make_app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#2f6fa7"))
    painter.setPen(QPen(QColor("#2f6fa7"), 1))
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


from PySide6.QtCore import Qt  # kept at end to avoid cluttering the public surface
