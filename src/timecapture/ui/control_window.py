from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QScrollArea,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..updater import UPDATE_HELP_URL


class ControlWindow(QMainWindow):
    start_requested = Signal()
    pause_requested = Signal()
    resume_requested = Signal()
    end_day_requested = Signal()
    review_requested = Signal()
    add_project_requested = Signal()
    manual_time_requested = Signal()
    settings_requested = Signal()
    export_requested = Signal()
    export_week_requested = Signal()
    summary_requested = Signal()
    edit_entries_requested = Signal()
    # Carries the version whose notice the user closed.
    update_dismissed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Time Capture")
        self.setMinimumSize(400, 480)
        self.resize(420, 600)
        self.setMaximumWidth(520)
        self.allow_close = False

        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroller.setFrameShape(QFrame.Shape.NoFrame)
        central = QWidget()
        scroller.setWidget(central)
        self.setCentralWidget(scroller)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        header.setSpacing(10)
        title = QLabel("Time Capture")
        title.setObjectName("Title")
        header.addWidget(title)
        header.addStretch()

        self.status_badge = QLabel("●  Idle")
        self.status_badge.setObjectName("StatusPill")
        self.status_badge.setProperty("status", "idle")
        self.status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.status_badge)

        settings_button = QToolButton()
        settings_button.setObjectName("IconButton")
        settings_button.setText("⚙")
        settings_button.setAccessibleName("Settings")
        settings_button.setToolTip("Settings")
        settings_button.setFixedSize(44, 44)
        settings_button.clicked.connect(self.settings_requested.emit)
        header.addWidget(settings_button)
        root.addLayout(header)

        # Update notice: one line, hidden (and taking no space) unless a newer
        # version is available.
        self.update_banner = QFrame()
        self.update_banner.setObjectName("UpdateBanner")
        banner = QHBoxLayout(self.update_banner)
        banner.setContentsMargins(12, 2, 4, 2)
        banner.setSpacing(4)
        self.update_label = QLabel()
        self.update_label.setObjectName("BannerText")
        banner.addWidget(self.update_label)
        banner.addStretch()
        self.update_help_button = QPushButton("How to update")
        self.update_help_button.setObjectName("Tertiary")
        self.update_help_button.setToolTip(UPDATE_HELP_URL)
        self.update_help_button.clicked.connect(self._open_update_help)
        banner.addWidget(self.update_help_button)
        self.update_close_button = QToolButton()
        self.update_close_button.setObjectName("BannerClose")
        self.update_close_button.setText("×")
        self.update_close_button.setAccessibleName("Dismiss update notice")
        self.update_close_button.setToolTip("Don't show this version again")
        self.update_close_button.setFixedSize(28, 28)
        self.update_close_button.clicked.connect(self._dismiss_update_notice)
        banner.addWidget(self.update_close_button)
        self.update_banner.setVisible(False)
        self._update_version = ""
        root.addWidget(self.update_banner)

        # Next check-in card
        checkin_card = QFrame()
        checkin_card.setObjectName("CheckInCard")
        checkin = QVBoxLayout(checkin_card)
        checkin.setContentsMargins(18, 16, 18, 16)
        checkin.setSpacing(7)

        eyebrow = QLabel("NEXT CHECK-IN")
        eyebrow.setObjectName("Eyebrow")
        checkin.addWidget(eyebrow)

        self.next_value = QLabel("—")
        self.next_value.setObjectName("CheckInTime")
        checkin_font = QFont("Segoe UI Variable Display", 36)
        checkin_font.setWeight(QFont.Weight.DemiBold)
        self.next_value.setFont(checkin_font)
        checkin.addWidget(self.next_value)

        self.interval_caption = QLabel("Every 30 minutes · Keep working. We'll keep track.")
        self.interval_caption.setObjectName("Caption")
        self.interval_caption.setWordWrap(True)
        checkin.addWidget(self.interval_caption)

        self.pause_button = QPushButton("Pause")
        self.pause_button.setObjectName("Primary")
        self.pause_button.setMinimumHeight(48)
        self.pause_button.clicked.connect(self.pause_requested.emit)
        checkin.addWidget(self.pause_button)

        state_buttons = QHBoxLayout()
        state_buttons.setSpacing(10)
        self.start_button = QPushButton("Start Day")
        self.start_button.setObjectName("Secondary")
        self.start_button.setMinimumHeight(44)
        self.start_button.clicked.connect(self.start_requested.emit)
        self.resume_button = QPushButton("Resume")
        self.resume_button.setObjectName("Secondary")
        self.resume_button.setMinimumHeight(44)
        self.resume_button.clicked.connect(self.resume_requested.emit)
        state_buttons.addWidget(self.start_button)
        state_buttons.addWidget(self.resume_button)
        checkin.addLayout(state_buttons)

        self.end_day_button = QPushButton("End Day")
        self.end_day_button.setObjectName("Secondary")
        self.end_day_button.setMinimumHeight(44)
        self.end_day_button.setToolTip(
            "Stop capture now. Any current partial interval will be left for Pending Review."
        )
        self.end_day_button.clicked.connect(self.end_day_requested.emit)
        checkin.addWidget(self.end_day_button)
        root.addWidget(checkin_card)

        # Pending review
        pending_row = QFrame()
        pending_row.setObjectName("PendingRow")
        pending_layout = QHBoxLayout(pending_row)
        pending_layout.setContentsMargins(4, 0, 4, 0)
        pending_layout.setSpacing(10)
        pending_text = QVBoxLayout()
        pending_text.setSpacing(1)
        pending_label = QLabel("Pending review")
        pending_label.setObjectName("SectionTitle")
        self.pending_value = QLabel("None")
        self.pending_value.setObjectName("Muted")
        pending_text.addWidget(pending_label)
        pending_text.addWidget(self.pending_value)
        pending_layout.addLayout(pending_text)
        pending_layout.addStretch()
        self.review_button = QPushButton("Review Pending")
        self.review_button.setObjectName("Secondary")
        self.review_button.setMinimumHeight(44)
        self.review_button.clicked.connect(self.review_requested.emit)
        pending_layout.addWidget(self.review_button)
        root.addWidget(pending_row)

        # Week card
        week_card = QFrame()
        week_card.setObjectName("WeekCard")
        week_layout = QVBoxLayout(week_card)
        week_layout.setContentsMargins(16, 14, 16, 16)
        week_layout.setSpacing(10)
        week_header = QHBoxLayout()
        week_title = QLabel("This week")
        week_title.setObjectName("SectionTitle")
        self.week_value = QLabel("0.0 h")
        self.week_value.setObjectName("WeekTotal")
        self.edit_entries_button = QPushButton("Edit entries…")
        self.edit_entries_button.setObjectName("Tertiary")
        self.edit_entries_button.setToolTip(
            "Correct the project, task or notes of logged time, or delete an entry."
        )
        self.edit_entries_button.clicked.connect(self.edit_entries_requested.emit)
        week_header.addWidget(week_title)
        week_header.addWidget(self.edit_entries_button)
        week_header.addStretch()
        week_header.addWidget(self.week_value)
        week_layout.addLayout(week_header)

        tiles = QHBoxLayout()
        tiles.setSpacing(4)
        # Tiles follow the Saturday-Friday work week but stay keyed by
        # date.weekday() (Mon=0 ... Sun=6) so lookups are order-independent.
        self.week_day_values: dict[int, QLabel] = {}
        self.week_day_tiles: dict[int, QFrame] = {}
        for weekday, day_name in (
            (5, "Sat"), (6, "Sun"), (0, "Mon"), (1, "Tue"),
            (2, "Wed"), (3, "Thu"), (4, "Fri"),
        ):
            tile = QFrame()
            tile.setObjectName("DayTile")
            tile.setProperty("hasHours", False)
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tile_layout = QVBoxLayout(tile)
            tile_layout.setContentsMargins(2, 7, 2, 7)
            tile_layout.setSpacing(2)
            day = QLabel(day_name)
            day.setObjectName("DayName")
            day.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value = QLabel("—")
            value.setObjectName("DayHours")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tile_layout.addWidget(day)
            tile_layout.addWidget(value)
            tiles.addWidget(tile, 1)
            self.week_day_tiles[weekday] = tile
            self.week_day_values[weekday] = value
        week_layout.addLayout(tiles)
        root.addWidget(week_card)

        # Actions 2x2
        action_grid = QGridLayout()
        action_grid.setHorizontalSpacing(10)
        action_grid.setVerticalSpacing(10)
        add_time = QPushButton("Add Time")
        add_time.setObjectName("Secondary")
        add_time.setMinimumHeight(44)
        add_time.clicked.connect(self.manual_time_requested.emit)
        add_project = QPushButton("Add Project")
        add_project.setObjectName("Secondary")
        add_project.setMinimumHeight(44)
        add_project.clicked.connect(self.add_project_requested.emit)
        summary = QPushButton("Weekly Summary")
        summary.setObjectName("Secondary")
        summary.setMinimumHeight(44)
        summary.clicked.connect(self.summary_requested.emit)

        export = QPushButton("Export ▾")
        export.setObjectName("Secondary")
        export.setMinimumHeight(44)
        export_menu = QMenu(export)
        export_week_action = export_menu.addAction("Export This Week")
        export_week_action.triggered.connect(self.export_week_requested.emit)
        export_more_action = export_menu.addAction("Export…")
        export_more_action.triggered.connect(self.export_requested.emit)
        export.setMenu(export_menu)

        action_grid.addWidget(add_time, 0, 0)
        action_grid.addWidget(add_project, 0, 1)
        action_grid.addWidget(summary, 1, 0)
        action_grid.addWidget(export, 1, 1)
        root.addLayout(action_grid)
        root.addStretch(1)

        self.update_state("idle", None, 30, 0, 0.0, {})

    @staticmethod
    def _refresh_style(widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

    def update_state(
        self,
        state: str,
        next_due: datetime | None,
        interval_minutes: int,
        pending_count: int,
        week_hours: float,
        week_daily_hours: dict[date, float],
    ) -> None:
        self.interval_caption.setText(
            f"Every {interval_minutes} minutes · Keep working. We'll keep track."
        )
        self.week_value.setText(f"{week_hours:.1f} h")
        by_weekday = {day.weekday(): hours for day, hours in week_daily_hours.items()}
        for weekday, label in self.week_day_values.items():
            hours = by_weekday.get(weekday, 0.0)
            label.setText(f"{hours:.1f} h" if hours > 0 else "—")
            tile = self.week_day_tiles[weekday]
            tile.setProperty("hasHours", hours > 0)
            self._refresh_style(tile)

        if state == "running":
            display_state = "Active"
            status_key = "active"
            self.start_button.setEnabled(False)
            self.pause_button.setEnabled(True)
            self.resume_button.setEnabled(False)
            self.end_day_button.setEnabled(True)
        elif state == "paused":
            display_state = "Paused"
            status_key = "paused"
            self.start_button.setEnabled(False)
            self.pause_button.setEnabled(False)
            self.resume_button.setEnabled(True)
            self.end_day_button.setEnabled(True)
        else:
            display_state = "Idle"
            status_key = "idle"
            self.start_button.setEnabled(True)
            self.pause_button.setEnabled(False)
            self.resume_button.setEnabled(False)
            self.end_day_button.setEnabled(False)

        self.status_badge.setText(f"●  {display_state}")
        self.status_badge.setAccessibleName(display_state)
        self.status_badge.setProperty("status", status_key)
        self._refresh_style(self.status_badge)
        self.next_value.setText(
            next_due.strftime("%I:%M %p").lstrip("0") if next_due else "—"
        )
        self.pending_value.setText(
            "None"
            if pending_count == 0
            else f"{pending_count} interval" + ("" if pending_count == 1 else "s")
        )
        self.review_button.setEnabled(pending_count > 0)

    def set_update_notice(self, version: str | None) -> None:
        """Show the banner for version, or hide it when version is empty/None."""
        self._update_version = version or ""
        self.update_label.setText(f"Version {version} available" if version else "")
        self.update_banner.setVisible(bool(version))

    def _open_update_help(self) -> None:
        QDesktopServices.openUrl(QUrl(UPDATE_HELP_URL))

    def _dismiss_update_notice(self) -> None:
        version = self._update_version
        self.set_update_notice(None)
        if version:
            self.update_dismissed.emit(version)

    def closeEvent(self, event) -> None:
        if self.allow_close:
            event.accept()
        else:
            event.ignore()
            self.hide()
