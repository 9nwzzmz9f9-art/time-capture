from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)


class ExportDialog(QDialog):
    PRESETS = (
        "Today",
        "Previous Day",
        "Last 5 Days",
        "Last 30 Days",
        "This Week",
        "Previous Week",
        "This Month",
        "All History",
        "Custom Range",
    )

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Time Capture")
        self.setMinimumWidth(410)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(14)

        title = QLabel("Choose the activity dates to export.")
        title.setObjectName("Subtitle")
        title.setWordWrap(True)
        root.addWidget(title)

        form = QFormLayout()
        form.setSpacing(12)
        self.preset_combo = QComboBox()
        self.preset_combo.addItems(self.PRESETS)
        self.preset_combo.setCurrentText("Last 5 Days")
        self.preset_combo.currentTextChanged.connect(self._apply_preset)
        form.addRow("Range", self.preset_combo)

        self.start_edit = QDateEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("MM/dd/yyyy")
        form.addRow("Start date", self.start_edit)

        self.end_edit = QDateEdit()
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("MM/dd/yyyy")
        form.addRow("End date", self.end_edit)
        root.addLayout(form)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("Subtitle")
        root.addWidget(self.summary_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Save
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Export")
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.start_edit.dateChanged.connect(self._dates_changed)
        self.end_edit.dateChanged.connect(self._dates_changed)
        self._apply_preset(self.preset_combo.currentText())

    def selected_range(self) -> tuple[date | None, date | None]:
        if self.preset_combo.currentText() == "All History":
            return None, None
        return self._to_date(self.start_edit.date()), self._to_date(self.end_edit.date())

    def _apply_preset(self, preset: str) -> None:
        today = date.today()
        start = today
        end = today
        custom = preset == "Custom Range"

        if preset == "Previous Day":
            start = end = today - timedelta(days=1)
        elif preset == "Last 5 Days":
            start = today - timedelta(days=4)
        elif preset == "Last 30 Days":
            start = today - timedelta(days=29)
        elif preset == "This Week":
            start = today - timedelta(days=(today.weekday() - 5) % 7)
        elif preset == "Previous Week":
            this_saturday = today - timedelta(days=(today.weekday() - 5) % 7)
            start = this_saturday - timedelta(days=7)
            end = this_saturday - timedelta(days=1)
        elif preset == "This Month":
            start = today.replace(day=1)
        elif preset == "All History":
            self.start_edit.setEnabled(False)
            self.end_edit.setEnabled(False)
            self.summary_label.setText("Exports every activity currently in the database.")
            return
        elif custom:
            self.start_edit.setEnabled(True)
            self.end_edit.setEnabled(True)
            self._update_summary()
            return

        self.start_edit.setEnabled(False)
        self.end_edit.setEnabled(False)
        self.start_edit.setDate(QDate(start.year, start.month, start.day))
        self.end_edit.setDate(QDate(end.year, end.month, end.day))
        self._update_summary()

    def _dates_changed(self) -> None:
        if self.preset_combo.currentText() == "Custom Range":
            self._update_summary()

    def _update_summary(self) -> None:
        start, end = self.selected_range()
        if start is None or end is None:
            return
        if start == end:
            self.summary_label.setText(self._friendly_date(start, include_weekday=True))
        else:
            self.summary_label.setText(
                f"{self._friendly_date(start)} through {self._friendly_date(end)}"
            )

    def _validate_and_accept(self) -> None:
        start, end = self.selected_range()
        if start is not None and end is not None and start > end:
            self.summary_label.setText("Start date must be on or before the end date.")
            return
        self.accept()


    @staticmethod
    def _friendly_date(value: date, include_weekday: bool = False) -> str:
        prefix = value.strftime("%A, ") if include_weekday else ""
        return f"{prefix}{value.strftime('%B')} {value.day}, {value.year}"

    @staticmethod
    def _to_date(value: QDate) -> date:
        return date(value.year(), value.month(), value.day())
