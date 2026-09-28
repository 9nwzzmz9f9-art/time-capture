from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Callable

from PySide6.QtCore import QDate, QTime, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)


class ManualEntryDialog(QDialog):
    add_project_requested = Signal()

    def __init__(
        self,
        projects: list[str],
        note_history_provider: Callable[[date], dict[str, list[str]]] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Time")
        self.setMinimumSize(560, 540)
        self.resize(620, 590)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._projects = list(projects)
        self._note_values: dict[str, str] = {}
        self._note_edits: dict[str, QComboBox] = {}
        self._note_history_provider = note_history_provider
        self._note_history: dict[str, list[str]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(10)

        title = QLabel("Add manual time")
        title.setObjectName("Title")
        root.addWidget(title)
        subtitle = QLabel(
            "Backfill work you missed while Time Capture was paused or not running. "
            "This does not change the fixed reminder schedule."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)

        now = datetime.now().astimezone().replace(second=0, microsecond=0)
        rounded_minute = now.minute - (now.minute % 5)
        end_default = now.replace(minute=rounded_minute)
        start_default = end_default - timedelta(hours=1)
        if start_default.date() != end_default.date():
            start_default = end_default.replace(hour=0, minute=0)

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("M/d/yyyy")
        self.date_edit.setDate(QDate(end_default.year, end_default.month, end_default.day))
        self.date_edit.dateChanged.connect(self._date_changed)
        form.addRow("Date", self.date_edit)

        self.start_edit = QTimeEdit()
        self.start_edit.setDisplayFormat("h:mm AP")
        self.start_edit.setTime(QTime(start_default.hour, start_default.minute))
        form.addRow("Start", self.start_edit)

        self.end_edit = QTimeEdit()
        self.end_edit.setDisplayFormat("h:mm AP")
        self.end_edit.setTime(QTime(end_default.hour, end_default.minute))
        form.addRow("End", self.end_edit)
        root.addLayout(form)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #b42318;")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter projects")
        self.search_edit.textChanged.connect(self._filter_projects)
        root.addWidget(self.search_edit)

        self.project_list = QListWidget()
        self.project_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.project_list.itemChanged.connect(self._project_selection_changed)
        self.project_list.setMinimumHeight(150)
        root.addWidget(self.project_list, stretch=1)

        notes_label = QLabel("Notes by project (optional)")
        root.addWidget(notes_label)

        self.notes_scroll = QScrollArea()
        self.notes_scroll.setWidgetResizable(True)
        self.notes_scroll.setMinimumHeight(72)
        self.notes_scroll.setMaximumHeight(170)
        self.notes_widget = QWidget()
        self.notes_layout = QVBoxLayout(self.notes_widget)
        self.notes_layout.setContentsMargins(0, 0, 0, 0)
        self.notes_layout.setSpacing(6)
        self.notes_scroll.setWidget(self.notes_widget)
        root.addWidget(self.notes_scroll)

        utility = QHBoxLayout()
        add_project = QPushButton("Add Project")
        add_project.clicked.connect(self.add_project_requested.emit)
        utility.addWidget(add_project)
        utility.addStretch()
        root.addLayout(utility)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        add_time = QPushButton("Add Time")
        add_time.setObjectName("Primary")
        add_time.setDefault(True)
        add_time.clicked.connect(self._submit)
        buttons.addWidget(cancel)
        buttons.addWidget(add_time)
        root.addLayout(buttons)

        self._populate_projects(self._projects)
        self._refresh_note_history()
        self._rebuild_note_fields()

    def selected_projects(self) -> list[str]:
        return [
            self.project_list.item(index).text()
            for index in range(self.project_list.count())
            if self.project_list.item(index).checkState() == Qt.CheckState.Checked
        ]

    def notes_by_project(self) -> dict[str, str]:
        self._sync_note_values()
        return {
            project: self._note_values.get(project, "").strip()
            for project in self.selected_projects()
        }

    def selected_datetimes(self) -> tuple[datetime, datetime]:
        selected_date = self.date_edit.date().toPython()
        start_time = self.start_edit.time().toPython()
        end_time = self.end_edit.time().toPython()
        # astimezone() on a naive datetime applies the Windows local timezone,
        # including the appropriate historical/current UTC offset for the date.
        start = datetime.combine(selected_date, start_time).astimezone()
        end = datetime.combine(selected_date, end_time).astimezone()
        return start, end

    def refresh_projects(self, projects: list[str], select_name: str | None = None) -> None:
        self._sync_note_values()
        selected = set(self.selected_projects())
        if select_name:
            selected.add(select_name)
        self._projects = list(projects)
        self._populate_projects(self._projects)
        self.project_list.blockSignals(True)
        try:
            for index in range(self.project_list.count()):
                item = self.project_list.item(index)
                if any(item.text().casefold() == name.casefold() for name in selected):
                    item.setCheckState(Qt.CheckState.Checked)
        finally:
            self.project_list.blockSignals(False)
        self._rebuild_note_fields()

    def _submit(self) -> None:
        projects = self.selected_projects()
        if not projects:
            self.show_error("Select at least one project.")
            return
        start, end = self.selected_datetimes()
        if end <= start:
            self.show_error("End time must be after start time.")
            return
        self.error_label.hide()
        self.accept()

    def show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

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

    def _project_selection_changed(self) -> None:
        self._sync_note_values()
        self._rebuild_note_fields()

    def _date_changed(self, _selected_date=None) -> None:
        self._sync_note_values()
        self._refresh_note_history()
        self._rebuild_note_fields()

    def _refresh_note_history(self) -> None:
        if self._note_history_provider is None:
            self._note_history = {}
            return
        self._note_history = self._note_history_provider(self.date_edit.date().toPython())

    def _sync_note_values(self) -> None:
        for project, edit in self._note_edits.items():
            self._note_values[project] = edit.currentText()

    def _clear_notes_layout(self) -> None:
        while self.notes_layout.count():
            item = self.notes_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._note_edits = {}

    def _rebuild_note_fields(self) -> None:
        self._clear_notes_layout()
        selected = self.selected_projects()
        if not selected:
            hint = QLabel("Select a project to add an optional note.")
            hint.setObjectName("Subtitle")
            self.notes_layout.addWidget(hint)
            self.notes_layout.addStretch()
            return

        for project in selected:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            label = QLabel(project)
            label.setMinimumWidth(150)
            edit = QComboBox()
            edit.setEditable(True)
            edit.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            edit.setMaxVisibleItems(12)
            edit.addItems(self._history_for_project(project))
            line_edit = edit.lineEdit()
            if line_edit is not None:
                line_edit.setPlaceholderText("Select a prior note or type a new one")
            completer = edit.completer()
            if completer is not None:
                completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                completer.setFilterMode(Qt.MatchFlag.MatchContains)
            edit.setCurrentText(self._note_values.get(project, ""))
            edit.currentTextChanged.connect(
                lambda text, project_name=project: self._note_values.__setitem__(
                    project_name, text
                )
            )
            row_layout.addWidget(label)
            row_layout.addWidget(edit, stretch=1)
            self.notes_layout.addWidget(row)
            self._note_edits[project] = edit
        self.notes_layout.addStretch()

    def _history_for_project(self, project: str) -> list[str]:
        key = project.casefold()
        for stored_project, notes in self._note_history.items():
            if stored_project.casefold() == key:
                return list(notes)
        return []
