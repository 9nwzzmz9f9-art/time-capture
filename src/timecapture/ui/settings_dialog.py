from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
)

from ..config import parse_workday_start


class SettingsDialog(QDialog):
    settings_submitted = Signal(dict)

    def __init__(self, settings: dict, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.setMinimumWidth(650)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(14)

        title = QLabel("Settings")
        title.setObjectName("Title")
        root.addWidget(title)

        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)

        self.interval = QSpinBox()
        self.interval.setRange(5, 240)
        self.interval.setSuffix(" minutes")
        self.interval.setValue(int(settings["reminder_interval_minutes"]))
        form.addRow("Reminder interval", self.interval)

        workday_start = parse_workday_start(settings.get("workday_start"))
        self.workday_start = QTimeEdit(QTime(workday_start.hour, workday_start.minute))
        self.workday_start.setDisplayFormat("h:mm AP")
        form.addRow("Workday starts", self.workday_start)

        self.start_windows = QCheckBox("Start Time Capture when I sign in")
        self.start_windows.setChecked(bool(settings["start_with_windows"]))
        form.addRow("Start with Windows", self.start_windows)

        self.launch_minimized = QCheckBox("Launch directly to the system tray")
        self.launch_minimized.setChecked(bool(settings["launch_minimized"]))
        form.addRow("Launch minimized", self.launch_minimized)

        self.weekly_friday_export = QCheckBox(
            "Automatically export the week (Sat–Fri) when Friday ends "
            "(or on Saturday/Sunday if Friday was not ended)"
        )
        self.weekly_friday_export.setChecked(
            bool(settings.get("auto_export_weekly_on_friday", True))
        )
        form.addRow("Weekly export", self.weekly_friday_export)

        self.check_updates = QCheckBox("Check for updates")
        self.check_updates.setToolTip(
            "Once a day, ask GitHub whether a newer version is available. "
            "Nothing about your time is sent."
        )
        self.check_updates.setChecked(bool(settings.get("check_for_updates", True)))
        form.addRow("Updates", self.check_updates)

        self.database_path = self._path_row(
            form,
            "Database location",
            str(settings["database_location"]),
            self._browse_database,
        )
        self.project_path = self._path_row(
            form,
            "Project list location",
            str(settings["project_list_location"]),
            self._browse_projects,
        )
        self.export_path = self._path_row(
            form,
            "Export folder",
            str(settings["export_location"]),
            self._browse_export,
        )

        root.addLayout(form)
        note = QLabel("Location changes take effect after the application restarts.")
        note.setObjectName("Subtitle")
        root.addWidget(note)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save Settings")
        save.setObjectName("Primary")
        save.clicked.connect(self._submit)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        root.addLayout(buttons)

    def _path_row(self, form, label: str, value: str, browse_callback) -> QLineEdit:
        row = QHBoxLayout()
        edit = QLineEdit(value)
        browse = QPushButton("Browse")
        browse.clicked.connect(browse_callback)
        row.addWidget(edit, stretch=1)
        row.addWidget(browse)
        form.addRow(label, row)
        return edit

    def _browse_database(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self, "Database Location", self.database_path.text(), "SQLite Database (*.db)"
        )
        if selected:
            self.database_path.setText(selected)

    def _browse_projects(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Project List", self.project_path.text(), "Excel Workbook (*.xlsx)"
        )
        if selected:
            self.project_path.setText(selected)

    def _browse_export(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, "Export Folder", self.export_path.text()
        )
        if selected:
            self.export_path.setText(selected)

    def _submit(self) -> None:
        changes = {
            "reminder_interval_minutes": self.interval.value(),
            "workday_start": self.workday_start.time().toString("HH:mm"),
            "start_with_windows": self.start_windows.isChecked(),
            "launch_minimized": self.launch_minimized.isChecked(),
            "auto_export_weekly_on_friday": self.weekly_friday_export.isChecked(),
            "check_for_updates": self.check_updates.isChecked(),
            "theme": "light",
            "database_location": self.database_path.text().strip(),
            "project_list_location": self.project_path.text().strip(),
            "export_location": self.export_path.text().strip(),
        }
        if not all(
            changes[key]
            for key in ("database_location", "project_list_location", "export_location")
        ):
            return
        self.settings_submitted.emit(changes)
