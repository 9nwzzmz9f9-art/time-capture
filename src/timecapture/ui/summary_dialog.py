from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


class SummaryDialog(QDialog):
    def __init__(
        self,
        title: str,
        daily_text: str,
        detailed_text: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 650)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        heading = QLabel(title)
        heading.setObjectName("Title")
        root.addWidget(heading)

        self.tabs = QTabWidget()
        self.daily_edit = self._make_text_tab(daily_text)
        self.detail_edit = self._make_text_tab(detailed_text)
        self.tabs.addTab(self.daily_edit, "Daily Summary")
        self.tabs.addTab(self.detail_edit, "Detailed / Audit")
        root.addWidget(self.tabs, stretch=1)

        buttons = QHBoxLayout()
        copy_button = QPushButton("Copy Current View")
        copy_button.clicked.connect(self._copy_current)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(copy_button)
        buttons.addStretch()
        buttons.addWidget(close_button)
        root.addLayout(buttons)

    @staticmethod
    def _make_text_tab(text: str) -> QWidget:
        edit = QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(text)
        edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        return edit

    def _copy_current(self) -> None:
        current = self.tabs.currentWidget()
        if isinstance(current, QPlainTextEdit):
            QGuiApplication.clipboard().setText(current.toPlainText())
