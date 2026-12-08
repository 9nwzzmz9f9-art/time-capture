from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Callable

from PySide6.QtCore import QDate, QSize, QTime, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ..manual_defaults import default_times, last_hour_times, start_of_day_times
from .layout_util import available_screen_size, fit_dialog_size
from .scrolling import ScrollSafeComboBox, WorkFirstProjectList


def _now() -> datetime:
    """Current local time rounded down to five minutes (patchable in tests)."""
    now = datetime.now().astimezone().replace(second=0, microsecond=0)
    return now.replace(minute=now.minute - (now.minute % 5))


class ManualEntryDialog(QDialog):
    add_project_requested = Signal()

    PREFERRED_SIZE = QSize(640, 700)
    MINIMUM_SIZE = QSize(480, 400)

    def __init__(
        self,
        projects: list[str],
        note_history_provider: Callable[[date], dict] | None = None,
        project_tasks: dict[str, list[str]] | None = None,
        last_end_provider: Callable[[date], datetime | None] | None = None,
        workday_start: time = time(9, 0),
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Time")
        # Fit the screen it opens on; the body scrolls and the action
        # buttons stay outside the scroll area, so they remain visible.
        self.setMinimumSize(self.MINIMUM_SIZE)
        available = available_screen_size(self, parent)
        self.resize(
            fit_dialog_size(self.PREFERRED_SIZE, self.MINIMUM_SIZE, available)
            if available is not None
            else self.PREFERRED_SIZE
        )
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._projects = list(projects)
        self._project_tasks = dict(project_tasks or {})
        self._task_values: dict[str, str] = {}
        self._task_edits: dict[str, QComboBox] = {}
        self._note_values: dict[tuple[str, str], str] = {}
        self._note_edits: dict[str, QComboBox] = {}
        self._note_history_provider = note_history_provider
        self._note_history: dict[str, dict[str, list[str]]] = {}
        self._last_end_provider = last_end_provider
        self._workday_start = workday_start
        # Once the user edits Start or End, date changes stop re-defaulting.
        self._times_edited = False
        self._applying_defaults = False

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

        today = _now().date()

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("M/d/yyyy")
        self.date_edit.setDate(QDate(today.year, today.month, today.day))
        self.date_edit.dateChanged.connect(self._date_changed)
        form.addRow("Date", self.date_edit)

        self.start_edit = QTimeEdit()
        self.start_edit.setDisplayFormat("h:mm AP")
        self.start_of_day_button = QPushButton("Start of day")
        self.start_of_day_button.setObjectName("Chip")
        self.start_of_day_button.clicked.connect(self._apply_start_of_day)
        form.addRow("Start", self._time_row(self.start_edit, self.start_of_day_button))

        self.end_edit = QTimeEdit()
        self.end_edit.setDisplayFormat("h:mm AP")
        self.last_hour_button = QPushButton("Last hour")
        self.last_hour_button.setObjectName("Chip")
        self.last_hour_button.clicked.connect(self._apply_last_hour)
        form.addRow("End", self._time_row(self.end_edit, self.last_hour_button))
        root.addLayout(form)

        self._apply_default_times(today)
        self.start_edit.timeChanged.connect(self._time_edited)
        self.end_edit.timeChanged.connect(self._time_edited)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #b42318;")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)

        # A single scrolling body prevents the project list from stealing all
        # available height and keeps Task/Note fields reachable at high DPI.
        # The action buttons stay outside this scroll area and remain visible.
        self.body_scroll = QScrollArea()
        self.body_scroll.setWidgetResizable(True)
        self.body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.body_widget = QWidget()
        self.body_layout = QVBoxLayout(self.body_widget)
        self.body_layout.setContentsMargins(0, 0, 4, 0)
        self.body_layout.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter projects")
        self.search_edit.textChanged.connect(self._filter_projects)
        self.body_layout.addWidget(self.search_edit)

        self.project_list = WorkFirstProjectList()
        self.project_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.project_list.itemChanged.connect(self._project_selection_changed)
        self.project_list.setFixedHeight(150)
        self.project_list.setToolTip(
            "Scroll to work details with the wheel; hold Shift to scroll the project list. "
            "You can also use Filter projects or the list scrollbar."
        )
        self.project_list.wheel_target = self.body_scroll
        self.body_layout.addWidget(self.project_list)

        self.details_label = QLabel("Work details")
        self.details_label.setObjectName("SectionTitle")
        self.body_layout.addWidget(self.details_label)

        # Note blocks participate in the single scrolling body instead of
        # being squeezed into the old 230px-tall nested scrolling region.
        self.notes_widget = QWidget()
        self.notes_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        self.notes_layout = QVBoxLayout(self.notes_widget)
        self.notes_layout.setContentsMargins(0, 0, 0, 0)
        self.notes_layout.setSpacing(8)
        self.body_layout.addWidget(self.notes_widget)
        self.body_layout.addStretch()
        self.body_scroll.setWidget(self.body_widget)
        root.addWidget(self.body_scroll, stretch=1)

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

    def tasks_by_project(self) -> dict[str, str]:
        return {
            project: self._task_values.get(project, "").strip()
            for project in self.selected_projects()
        }

    def notes_by_project(self) -> dict[str, str]:
        self._sync_note_values()
        return {
            project: self._note_values.get(
                (project, self._task_values.get(project, "")), ""
            ).strip()
            for project in self.selected_projects()
        }

    def selected_datetimes(self) -> tuple[datetime, datetime]:
        selected_date = self.date_edit.date().toPython()
        start_time = self.start_edit.time().toPython()
        end_time = self.end_edit.time().toPython()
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
        missing_tasks = [
            project
            for project in projects
            if self._tasks_for_project(project) and not self._task_values.get(project, "")
        ]
        if missing_tasks:
            self.show_error(f"Select a task for {missing_tasks[0]}.")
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
        previously_shown = set(self._note_edits)
        self._sync_note_values()
        self._rebuild_note_fields()
        newly_selected = [
            name for name in self.selected_projects() if name not in previously_shown
        ]
        if newly_selected:
            QTimer.singleShot(
                0, lambda name=newly_selected[-1]: self._show_work_field(name)
            )

    def _show_work_field(self, project: str) -> None:
        field = self._task_edits.get(project) or self._note_edits.get(project)
        if field is not None:
            self.body_scroll.ensureWidgetVisible(field, 0, 24)

    def _date_changed(self, _selected_date=None) -> None:
        if not self._times_edited:
            self._apply_default_times(self.date_edit.date().toPython())
        self._sync_note_values()
        self._refresh_note_history()
        self._rebuild_note_fields()

    def _apply_default_times(self, selected_date: date) -> None:
        last_end = None
        if self._last_end_provider is not None:
            last_end = self._last_end_provider(selected_date)
        if last_end is not None and (last_end.second or last_end.microsecond):
            # The time fields show minutes only; round up so the new block
            # never overlaps the logged one by a few seconds.
            last_end = last_end.replace(second=0, microsecond=0) + timedelta(minutes=1)
        start, end = default_times(
            selected_date, _now(), last_end, workday_start=self._workday_start
        )
        self._applying_defaults = True
        try:
            self.start_edit.setTime(QTime(start.hour, start.minute))
            self.end_edit.setTime(QTime(end.hour, end.minute))
        finally:
            self._applying_defaults = False

    @staticmethod
    def _time_row(edit: QTimeEdit, preset: QPushButton) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(edit, stretch=1)
        row.addWidget(preset)
        return row

    def _apply_start_of_day(self) -> None:
        selected_date = self.date_edit.date().toPython()
        self._apply_preset(*start_of_day_times(selected_date, _now(), self._workday_start))

    def _apply_last_hour(self) -> None:
        start, end = last_hour_times(_now())
        # "Last hour" means right now, so it also moves the date to today.
        self._times_edited = True
        self.date_edit.setDate(QDate(end.year, end.month, end.day))
        self._apply_preset(start, end)

    def _apply_preset(self, start: datetime, end: datetime) -> None:
        # A preset counts as the user's choice: date changes keep these times.
        self._times_edited = True
        self.start_edit.setTime(QTime(start.hour, start.minute))
        self.end_edit.setTime(QTime(end.hour, end.minute))
        self.error_label.hide()

    def _time_edited(self, _time=None) -> None:
        if not self._applying_defaults:
            self._times_edited = True

    def _refresh_note_history(self) -> None:
        if self._note_history_provider is None:
            self._note_history = {}
            return
        raw = self._note_history_provider(self.date_edit.date().toPython())
        self._note_history = self._normalize_note_history(raw)

    @staticmethod
    def _normalize_note_history(history: dict) -> dict[str, dict[str, list[str]]]:
        normalized: dict[str, dict[str, list[str]]] = {}
        for project, value in history.items():
            if isinstance(value, dict):
                normalized[project] = {
                    str(task or ""): list(notes)
                    for task, notes in value.items()
                }
            else:
                normalized[project] = {"": list(value)}
        return normalized

    def _sync_note_values(self) -> None:
        for project, edit in self._note_edits.items():
            task = self._task_values.get(project, "")
            self._note_values[(project, task)] = edit.currentText()

    def _clear_notes_layout(self) -> None:
        while self.notes_layout.count():
            item = self.notes_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._note_edits = {}
        self._task_edits = {}

    def _rebuild_note_fields(self) -> None:
        self._clear_notes_layout()
        selected = self.selected_projects()
        if not selected:
            hint = QLabel("Select a project to choose a task (when available) and add a note.")
            hint.setObjectName("Subtitle")
            self.notes_layout.addWidget(hint)
            self.notes_layout.addStretch()
            return

        for project in selected:
            block = QFrame()
            block.setObjectName("NoteBlock")
            block_layout = QVBoxLayout(block)
            block_layout.setContentsMargins(10, 8, 10, 8)
            block_layout.setSpacing(6)

            label = QLabel(project)
            label.setObjectName("ProjectName")
            block_layout.addWidget(label)

            tasks = self._tasks_for_project(project)
            if tasks:
                task_combo = ScrollSafeComboBox()
                task_combo.addItem("Select task…", "")
                for task in tasks:
                    task_combo.addItem(task, task)
                current_task = self._task_values.get(project, "")
                for index in range(1, task_combo.count()):
                    if task_combo.itemText(index).casefold() == current_task.casefold():
                        task_combo.setCurrentIndex(index)
                        break
                self._task_values[project] = str(task_combo.currentData() or "")
                task_combo.currentIndexChanged.connect(
                    lambda _index, project_name=project, combo=task_combo: self._task_changed(
                        project_name, str(combo.currentData() or "")
                    )
                )
                block_layout.addWidget(task_combo)
                self._task_edits[project] = task_combo
            else:
                self._task_values[project] = ""

            note_combo = self._make_note_combo(project)
            block_layout.addWidget(note_combo)
            self.notes_layout.addWidget(block)
            self._note_edits[project] = note_combo
        self.notes_layout.addStretch()

    def _make_note_combo(self, project: str) -> QComboBox:
        task = self._task_values.get(project, "")
        edit = ScrollSafeComboBox()
        edit.setEditable(True)
        edit.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        edit.setMaxVisibleItems(12)
        edit.addItems(self._history_for_project_task(project, task))
        line_edit = edit.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("Select a prior note or type a new one")
        completer = edit.completer()
        if completer is not None:
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
        edit.setCurrentText(self._note_values.get((project, task), ""))
        edit.currentTextChanged.connect(
            lambda text, project_name=project: self._note_values.__setitem__(
                (project_name, self._task_values.get(project_name, "")), text
            )
        )
        return edit

    def _task_changed(self, project: str, task: str) -> None:
        old_task = self._task_values.get(project, "")
        old_edit = self._note_edits.get(project)
        if old_edit is not None:
            self._note_values[(project, old_task)] = old_edit.currentText()
        self._task_values[project] = task
        self._rebuild_note_fields()
        QTimer.singleShot(0, lambda name=project: self._show_work_field(name))

    def _tasks_for_project(self, project: str) -> list[str]:
        key = project.casefold()
        for stored_project, tasks in self._project_tasks.items():
            if stored_project.casefold() == key:
                return list(tasks)
        return []

    def _history_for_project_task(self, project: str, task: str) -> list[str]:
        project_key = project.casefold()
        task_key = task.casefold()
        for stored_project, by_task in self._note_history.items():
            if stored_project.casefold() != project_key:
                continue
            for stored_task, notes in by_task.items():
                if stored_task.casefold() == task_key:
                    return list(notes)
        return []
