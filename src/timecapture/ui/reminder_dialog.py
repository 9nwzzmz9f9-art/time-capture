from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class ReminderDialog(QDialog):
    save_requested = Signal(list, dict)
    save_and_end_day_requested = Signal(list, dict)
    skip_requested = Signal()
    skip_remaining_requested = Signal()
    add_project_requested = Signal()
    cancelled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Time Capture")
        self.setMinimumSize(560, 500)
        self.resize(620, 560)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._action_in_progress = False
        self._projects: list[str] = []
        self._last_context: dict[str, str] = {}
        self._pending_count = 1
        self._note_values: dict[str, str] = {}
        self._note_edits: dict[str, QComboBox] = {}
        self._note_history: dict[str, list[str]] = {}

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
        self.project_list.itemChanged.connect(self._project_selection_changed)
        self.project_list.setMinimumHeight(190)
        root.addWidget(self.project_list, stretch=1)

        self.notes_label = QLabel("Notes by project (optional)")
        root.addWidget(self.notes_label)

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

        utility_row = QHBoxLayout()
        self.same_last_button = QPushButton("Same as Last")
        self.same_last_button.setToolTip("Copy previous projects and their notes")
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

        self._rebuild_note_fields()
        self._update_save_state()

    def prepare(
        self,
        start_time: datetime,
        end_time: datetime,
        projects: list[str],
        last_context: dict[str, str],
        pending_count: int,
        note_history: dict[str, list[str]] | None = None,
    ) -> None:
        self._action_in_progress = False
        self._projects = projects
        self._last_context = dict(last_context)
        self._note_values = {}
        self._note_history = dict(note_history or {})
        elapsed = max(0, round((end_time - start_time).total_seconds() / 60))
        start_text = start_time.strftime("%I:%M %p").lstrip("0")
        end_text = end_time.strftime("%I:%M %p").lstrip("0")
        date_text = start_time.strftime("%a, %b %d").replace(" 0", " ")
        self.interval_label.setText(
            f"{date_text}  -  {start_text} - {end_text}  -  {elapsed} minutes"
        )
        self.search_edit.clear()
        self._populate_projects(projects)
        self._rebuild_note_fields()
        self.same_last_button.setEnabled(bool(last_context))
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

    def notes_by_project(self) -> dict[str, str]:
        self._sync_note_values()
        return {
            project: self._note_values.get(project, "").strip()
            for project in self.selected_projects()
        }

    def select_project(self, name: str) -> None:
        for index in range(self.project_list.count()):
            item = self.project_list.item(index)
            if item.text().casefold() == name.casefold():
                item.setCheckState(Qt.CheckState.Checked)
                self.project_list.scrollToItem(item)
                return

    def select_last_projects(self) -> None:
        self._sync_note_values()
        targets = {item.casefold() for item in self._last_context}
        self.project_list.blockSignals(True)
        try:
            for index in range(self.project_list.count()):
                item = self.project_list.item(index)
                item.setCheckState(
                    Qt.CheckState.Checked
                    if item.text().casefold() in targets
                    else Qt.CheckState.Unchecked
                )
        finally:
            self.project_list.blockSignals(False)

        last_by_key = {project.casefold(): note for project, note in self._last_context.items()}
        self._note_values = {
            project: last_by_key.get(project.casefold(), "")
            for project in self.selected_projects()
        }
        self._rebuild_note_fields()
        self._update_save_state()
        if self._note_edits:
            first = next(iter(self._note_edits.values()))
            line_edit = first.lineEdit()
            if line_edit is not None:
                line_edit.setFocus()
                line_edit.setCursorPosition(len(first.currentText()))
            else:
                first.setFocus()

    def refresh_projects(self, projects: list[str], select_name: str | None = None) -> None:
        self._sync_note_values()
        selected = set(self.selected_projects())
        if select_name:
            selected.add(select_name)
        self._projects = projects
        self._populate_projects(projects)
        self.project_list.blockSignals(True)
        try:
            for index in range(self.project_list.count()):
                item = self.project_list.item(index)
                if any(item.text().casefold() == name.casefold() for name in selected):
                    item.setCheckState(Qt.CheckState.Checked)
        finally:
            self.project_list.blockSignals(False)
        self._rebuild_note_fields()
        self._update_save_state()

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
        self._update_save_state()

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
            options = self._history_for_project(project)
            edit.addItems(options)
            line_edit = edit.lineEdit()
            if line_edit is not None:
                line_edit.setPlaceholderText(
                    "Select a prior note or type a new one; blank can continue if applicable"
                )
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

    def _update_save_state(self) -> None:
        has_project = bool(self.selected_projects())
        self.save_button.setEnabled(has_project)
        self.end_day_button.setEnabled(has_project)

    def _save(self) -> None:
        projects = self.selected_projects()
        if not projects:
            return
        self._action_in_progress = True
        self.save_requested.emit(projects, self.notes_by_project())

    def _save_and_end_day(self) -> None:
        projects = self.selected_projects()
        if not projects:
            return
        self._action_in_progress = True
        self.save_and_end_day_requested.emit(projects, self.notes_by_project())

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
