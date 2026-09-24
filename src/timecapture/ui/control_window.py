from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class ControlWindow(QMainWindow):
    start_requested = Signal()
    pause_requested = Signal()
    resume_requested = Signal()
    review_requested = Signal()
    add_project_requested = Signal()
    manual_time_requested = Signal()
    settings_requested = Signal()
    export_requested = Signal()
    export_week_requested = Signal()
    summary_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Time Capture")
        self.setMinimumSize(620, 360)
        self.resize(700, 410)
        self.allow_close = False

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        title = QLabel("Time Capture")
        title.setObjectName("Title")
        header.addWidget(title)
        header.addStretch()
        self.status_badge = QLabel("Idle")
        self.status_badge.setObjectName("StatusBadge")
        header.addWidget(self.status_badge)
        root.addLayout(header)

        subtitle = QLabel("Keep working. We'll keep track.")
        subtitle.setObjectName("Subtitle")
        root.addWidget(subtitle)

        summary_row = QHBoxLayout()
        summary_row.setSpacing(14)

        status_card = QFrame()
        status_card.setObjectName("Card")
        status_layout = QGridLayout(status_card)
        status_layout.setContentsMargins(22, 18, 22, 18)
        status_layout.setHorizontalSpacing(18)
        status_layout.setVerticalSpacing(12)
        status_layout.addWidget(QLabel("Status"), 0, 0)
        self.state_value = QLabel("Idle")
        self.state_value.setStyleSheet("font-weight: 600;")
        status_layout.addWidget(self.state_value, 0, 1)
        status_layout.addWidget(QLabel("Next reminder"), 1, 0)
        self.next_value = QLabel("-")
        status_layout.addWidget(self.next_value, 1, 1)
        status_layout.addWidget(QLabel("Capture interval"), 2, 0)
        self.interval_value = QLabel("30 minutes")
        status_layout.addWidget(self.interval_value, 2, 1)
        status_layout.addWidget(QLabel("Pending review"), 3, 0)
        self.pending_value = QLabel("None")
        status_layout.addWidget(self.pending_value, 3, 1)
        status_layout.setColumnStretch(1, 1)
        summary_row.addWidget(status_card, stretch=3)

        week_card = QFrame()
        week_card.setObjectName("Card")
        week_layout = QGridLayout(week_card)
        week_layout.setContentsMargins(22, 18, 22, 18)
        week_layout.setHorizontalSpacing(18)
        week_layout.setVerticalSpacing(5)
        week_title = QLabel("This Week")
        week_title.setObjectName("MetricTitle")
        week_layout.addWidget(week_title, 0, 0, 1, 2)

        self.week_day_values: dict[int, QLabel] = {}
        for row, (weekday, label) in enumerate(
            [(0, "Mon"), (1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri")],
            start=1,
        ):
            week_layout.addWidget(QLabel(label), row, 0)
            value = QLabel("0.0 h")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            week_layout.addWidget(value, row, 1)
            self.week_day_values[weekday] = value

        total_label = QLabel("Total")
        total_label.setStyleSheet("font-weight: 600;")
        week_layout.addWidget(total_label, 6, 0)
        self.week_value = QLabel("0.0 h")
        self.week_value.setStyleSheet("font-weight: 700;")
        self.week_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        week_layout.addWidget(self.week_value, 6, 1)
        week_layout.setColumnStretch(0, 1)
        summary_row.addWidget(week_card, stretch=2)

        root.addLayout(summary_row)

        primary_row = QHBoxLayout()
        self.start_button = QPushButton("Start Day")
        self.start_button.setObjectName("Primary")
        self.start_button.clicked.connect(self.start_requested.emit)
        self.pause_button = QPushButton("Pause")
        self.pause_button.clicked.connect(self.pause_requested.emit)
        self.resume_button = QPushButton("Resume")
        self.resume_button.clicked.connect(self.resume_requested.emit)
        self.review_button = QPushButton("Review Pending")
        self.review_button.clicked.connect(self.review_requested.emit)
        primary_row.addWidget(self.start_button)
        primary_row.addWidget(self.pause_button)
        primary_row.addWidget(self.resume_button)
        primary_row.addStretch()
        primary_row.addWidget(self.review_button)
        root.addLayout(primary_row)

        secondary_row = QHBoxLayout()
        add_time = QPushButton("Add Time")
        add_time.clicked.connect(self.manual_time_requested.emit)
        add_project = QPushButton("Add Project")
        add_project.clicked.connect(self.add_project_requested.emit)
        summary = QPushButton("Weekly Summary")
        summary.clicked.connect(self.summary_requested.emit)
        export_week = QPushButton("Export This Week")
        export_week.clicked.connect(self.export_week_requested.emit)
        export = QPushButton("Export...")
        export.clicked.connect(self.export_requested.emit)
        settings = QPushButton("Settings")
        settings.clicked.connect(self.settings_requested.emit)
        secondary_row.addWidget(add_time)
        secondary_row.addWidget(add_project)
        secondary_row.addWidget(summary)
        secondary_row.addWidget(export_week)
        secondary_row.addWidget(export)
        secondary_row.addStretch()
        secondary_row.addWidget(settings)
        root.addLayout(secondary_row)
        root.addStretch()

        self.update_state("idle", None, 30, 0, 0.0, {})

    def update_state(
        self,
        state: str,
        next_due: datetime | None,
        interval_minutes: int,
        pending_count: int,
        week_hours: float,
        week_daily_hours: dict[date, float],
    ) -> None:
        self.interval_value.setText(f"{interval_minutes} minutes")
        self.week_value.setText(f"{week_hours:.1f} h")
        by_weekday = {day.weekday(): hours for day, hours in week_daily_hours.items()}
        for weekday, label in self.week_day_values.items():
            label.setText(f"{by_weekday.get(weekday, 0.0):.1f} h")

        if state == "running":
            display_state = "Active"
            self.start_button.setEnabled(False)
            self.pause_button.setEnabled(True)
            self.resume_button.setEnabled(False)
        elif state == "paused":
            display_state = "Paused"
            self.start_button.setEnabled(False)
            self.pause_button.setEnabled(False)
            self.resume_button.setEnabled(True)
        else:
            display_state = "Idle"
            self.start_button.setEnabled(True)
            self.pause_button.setEnabled(False)
            self.resume_button.setEnabled(False)

        self.status_badge.setText(display_state)
        self.state_value.setText(display_state)
        self.next_value.setText(
            next_due.strftime("%I:%M %p").lstrip("0") if next_due else "-"
        )
        self.pending_value.setText(
            "None"
            if pending_count == 0
            else f"{pending_count} interval" + ("" if pending_count == 1 else "s")
        )
        self.review_button.setEnabled(pending_count > 0)

    def closeEvent(self, event) -> None:
        if self.allow_close:
            event.accept()
        else:
            event.ignore()
            self.hide()
