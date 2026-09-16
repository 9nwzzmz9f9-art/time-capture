from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)


class ReminderDialog(QDialog):
    save_requested = Signal(list, str)
    save_and_end_day_requested = Signal(list, str)
    skip_requested = Signal()
    skip_remaining_requested = Signal()
    add_project_requested = Signal()
    cancelled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Time Capture")
        self.setMinimumSize(560, 510)
        self.resize(610, 555)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._action_in_progress = False
        self._projects: list[str] = []
        self._last_projects: list[str] = []
        self._last_notes = ""
        self._pending_count = 1

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(9)

        title = QLabel("What have you been working on?")
        title.setObjectName("Title")
        root.addWidget(title)

        self.interval_label = QLabel("")
        self.interval_label.setObjectName("Subtitle")
        root.addWidget(self.interval_label)

        self.queue_label = QLabel("")
        self.queue_label.setObjectName("StatusBadge")
        self.queue_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.queue_label, alignment=Qt.AlignmentFlag.AlignLeft)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter projects")
        self.search_edit.textChanged.connect(self._filter_projects)
        root.addWidget(self.search_edit)

        self.project_list = QListWidget()
        self.project_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.project_list.itemChanged.connect(self._update_save_state)
        self.project_list.setMinimumHeight(205)
        root.addWidget(self.project_list, stretch=1)

        note_label = QLabel("Notes (optional)")
        root.addWidget(note_label)
        self.notes_edit = QTextEdit()
        self.notes_edit.setPlaceholderText("Briefly describe the work, decision, or deliverable.")
        self.notes_edit.setMinimumHeight(70)
        self.notes_edit.setMaximumHeight(90)
        root.addWidget(self.notes_edit)

        utility_row = QHBoxLayout()
        self.same_last_button = QPushButton("Same as Last")
        self.same_last_button.setToolTip("Copy previous projects and notes")
        self.same_last_button.clicked.connect(self.select_last_projects)
        add_project = QPushButton("Add Project")
        add_project.clicked.connect(self.add_project_requested.emit)
        utility_row.addWidget(self.same_last_button)
        utility_row.addWidget(add_project)
        utility_row.addStretch()
        root.addLayout(utility_row)

        action_row = QHBoxLayout()
        self.end_day_button = QPushButton("Save & End Day")
        self.end_day_button.setObjectName("Danger")
        self.end_day_button.clicked.connect(self._save_and_end_day)
        skip = QPushButton("Skip This")
        skip.clicked.connect(self._skip)
        self.skip_remaining_button = QPushButton("Skip Remaining…")
        self.skip_remaining_button.setToolTip("Skip all intervals that are still pending")
        self.skip_remaining_button.clicked.connect(self._skip_remaining)
        cancel = QPushButton("Review Later")
        cancel.clicked.connect(self._cancel)
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("Primary")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        action_row.addWidget(self.end_day_button)
        action_row.addStretch()
        action_row.addWidget(skip)
        action_row.addWidget(self.skip_remaining_button)
        action_row.addWidget(cancel)
        action_row.addWidget(self.save_button)
        root.addLayout(action_row)

        self._update_save_state()

    def prepare(
        self,
        start_time: datetime,
        end_time: datetime,
        projects: list[str],
        last_projects: list[str],
        last_notes: str,
        pending_count: int,
    ) -> None:
        self._action_in_progress = False
        self._projects = projects
        self._last_projects = last_projects
        self._last_notes = last_notes
        elapsed = max(0, round((end_time - start_time).total_seconds() / 60))
        start_text = start_time.strftime("%I:%M %p").lstrip("0")
        end_text = end_time.strftime("%I:%M %p").lstrip("0")
        date_text = start_time.strftime("%a, %b %d").replace(" 0", " ")
        self.interval_label.setText(
            f"{date_text}  -  {start_text} - {end_text}  -  {elapsed} minutes"
        )
        self.search_edit.clear()
        self.notes_edit.clear()
        self._populate_projects(projects)
        self.same_last_button.setEnabled(bool(last_projects or last_notes))
        self.update_pending_count(pending_count)
        self._update_save_state()

    def update_pending_count(self, pending_count: int) -> None:
        self._pending_count = max(1, pending_count)
        if self._pending_count == 1:
            self.queue_label.setText("1 interval to review")
            self.save_button.setText("Save")
            self.skip_remaining_button.setVisible(False)
        else:
            self.queue_label.setText(f"{self._pending_count} intervals to review")
            self.save_button.setText("Save & Next")
            self.skip_remaining_button.setVisible(True)

    def selected_projects(self) -> list[str]:
        selected: list[str] = []
        for index in range(self.project_list.count()):
            item = self.project_list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(item.text())
        return selected

    def select_project(self, name: str) -> None:
        for index in range(self.project_list.count()):
            item = self.project_list.item(index)
            if item.text().casefold() == name.casefold():
                item.setCheckState(Qt.CheckState.Checked)
                self.project_list.scrollToItem(item)
                return

    def select_last_projects(self) -> None:
        targets = {item.casefold() for item in self._last_projects}
        for index in range(self.project_list.count()):
            item = self.project_list.item(index)
            item.setCheckState(
                Qt.CheckState.Checked
                if item.text().casefold() in targets
                else Qt.CheckState.Unchecked
            )
        self.notes_edit.setPlainText(self._last_notes)
        self.notes_edit.setFocus()
        self.notes_edit.moveCursor(QTextCursor.MoveOperation.End)

    def refresh_projects(self, projects: list[str], select_name: str | None = None) -> None:
        selected = set(self.selected_projects())
        self._projects = projects
        self._populate_projects(projects)
        for name in selected:
            self.select_project(name)
        if select_name:
            self.select_project(select_name)

    def _populate_projects(self, projects: list[str]) -> None:
        self.project_list.blockSignals(True)
        self.project_list.clear()
        for project in projects:
            item = QListWidgetItem(project)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.project_list.addItem(item)
        self.project_list.blockSignals(False)

    def _filter_projects(self, text: str) -> None:
        query = text.strip().casefold()
        for index in range(self.project_list.count()):
            item = self.project_list.item(index)
            item.setHidden(query not in item.text().casefold())

    def _update_save_state(self) -> None:
        has_project = bool(self.selected_projects())
        self.save_button.setEnabled(has_project)
        self.end_day_button.setEnabled(has_project)

    def _save(self) -> None:
        projects = self.selected_projects()
        if not projects:
            return
        self._action_in_progress = True
        self.save_requested.emit(projects, self.notes_edit.toPlainText().strip())

    def _save_and_end_day(self) -> None:
        projects = self.selected_projects()
        if not projects:
            return
        self._action_in_progress = True
        self.save_and_end_day_requested.emit(
            projects, self.notes_edit.toPlainText().strip()
        )

    def _skip(self) -> None:
        self._action_in_progress = True
        self.skip_requested.emit()

    def _skip_remaining(self) -> None:
        self.skip_remaining_requested.emit()

    def _cancel(self) -> None:
        self._action_in_progress = True
        self.cancelled.emit()

    def closeEvent(self, event) -> None:
        if not self._action_in_progress:
            self.cancelled.emit()
        event.accept()
