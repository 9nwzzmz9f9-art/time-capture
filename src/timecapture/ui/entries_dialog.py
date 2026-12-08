"""Review, correct and delete logged activity entries.

Only project, task and notes can be edited. A wrong time is fixed by deleting
the entry and entering it again, so interval maths can never be silently broken.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Callable

from PySide6.QtCore import QDate, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from timecapture.database import DatabaseManager
from timecapture.models import ActivityRecord

from .layout_util import available_screen_size, fit_dialog_size

NO_TASK_LABEL = "(No task)"
ERROR_STYLE = "color: #b42318;"


def _clock(value: datetime) -> str:
    return value.strftime("%I:%M %p").lstrip("0")


def _day(value: datetime) -> str:
    return value.strftime("%a, %b %d").replace(" 0", " ")


def _entries(count: int) -> str:
    return f"{count} entr{'y' if count == 1 else 'ies'}"


class EntryEditDialog(QDialog):
    """Edit one entry's project, task and notes; times are shown read-only."""

    def __init__(
        self,
        record: ActivityRecord,
        projects: list[str],
        project_tasks: dict[str, list[str]] | None = None,
        note_history: dict[str, dict[str, list[str]]] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Entry")
        self.setMinimumWidth(440)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._project_tasks = dict(project_tasks or {})
        self._note_history = dict(note_history or {})
        self._original_task = record.task

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        title = QLabel("Edit entry")
        title.setObjectName("Title")
        root.addWidget(title)

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.addRow("Date", QLabel(_day(record.start_time)))
        form.addRow("Start", QLabel(_clock(record.start_time)))
        form.addRow("End", QLabel(_clock(record.end_time)))

        self.project_combo = QComboBox()
        self.project_combo.setEditable(True)
        self.project_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        names = list(projects)
        if not any(name.casefold() == record.project.casefold() for name in names):
            names.append(record.project)
        self.project_combo.addItems(names)
        self.project_combo.setCurrentText(record.project)
        form.addRow("Project", self.project_combo)

        self.task_combo = QComboBox()
        form.addRow("Task", self.task_combo)

        self.notes_combo = QComboBox()
        self.notes_combo.setEditable(True)
        self.notes_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.notes_combo.setMaxVisibleItems(12)
        line_edit = self.notes_combo.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("Select a prior note or type a new one")
        form.addRow("Notes", self.notes_combo)
        root.addLayout(form)

        times_note = QLabel("Times can't be changed — delete and re-enter instead.")
        times_note.setObjectName("Caption")
        times_note.setWordWrap(True)
        root.addWidget(times_note)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet(ERROR_STYLE)
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("Primary")
        save.setDefault(True)
        save.clicked.connect(self._submit)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        root.addLayout(buttons)

        self._refresh_tasks(record.task)
        self._refresh_notes()
        self.notes_combo.setCurrentText(record.notes)
        self.project_combo.currentTextChanged.connect(self._project_changed)
        self.task_combo.currentIndexChanged.connect(lambda _index: self._refresh_notes())

    def project(self) -> str:
        typed = self.project_combo.currentText().strip()
        for index in range(self.project_combo.count()):
            if self.project_combo.itemText(index).casefold() == typed.casefold():
                return self.project_combo.itemText(index)
        return typed

    def task(self) -> str:
        return str(self.task_combo.currentData() or "")

    def notes(self) -> str:
        return self.notes_combo.currentText().strip()

    def _submit(self) -> None:
        if not self.project():
            self.error_label.setText("Project cannot be blank.")
            self.error_label.show()
            return
        self.accept()

    def _project_changed(self, _text: str) -> None:
        self._refresh_tasks(self.task())
        self._refresh_notes()

    def _refresh_tasks(self, keep: str) -> None:
        tasks = self._lookup(self._project_tasks, self.project()) or []
        # Keep an entry's existing task selectable even if the task list no
        # longer offers it, so saving an unrelated change never drops it.
        if self._original_task and not any(
            task.casefold() == self._original_task.casefold() for task in tasks
        ):
            tasks = [*tasks, self._original_task]
        self.task_combo.blockSignals(True)
        try:
            self.task_combo.clear()
            self.task_combo.addItem(NO_TASK_LABEL, "")
            for task in tasks:
                self.task_combo.addItem(task, task)
            for index in range(1, self.task_combo.count()):
                if self.task_combo.itemText(index).casefold() == keep.casefold():
                    self.task_combo.setCurrentIndex(index)
                    break
        finally:
            self.task_combo.blockSignals(False)

    def _refresh_notes(self) -> None:
        """Offer the day's notes, this project/task's first."""
        current = self.notes_combo.currentText()
        by_task = self._lookup(self._note_history, self.project()) or {}
        preferred = list(self._lookup(by_task, self.task()) or [])
        others = [
            note
            for project_notes in self._note_history.values()
            for notes in project_notes.values()
            for note in notes
        ]
        seen: set[str] = set()
        ordered: list[str] = []
        for note in preferred + others:
            if note.casefold() not in seen:
                seen.add(note.casefold())
                ordered.append(note)
        self.notes_combo.blockSignals(True)
        try:
            self.notes_combo.clear()
            self.notes_combo.addItems(ordered)
            self.notes_combo.setCurrentText(current)
        finally:
            self.notes_combo.blockSignals(False)

    @staticmethod
    def _lookup(mapping: dict, key: str):
        for stored, value in mapping.items():
            if str(stored).casefold() == key.casefold():
                return value
        return None


class EntriesDialog(QDialog):
    """List logged activities for a date range and edit or delete them."""

    # Describes each write as it happens, so the caller can log it.
    entry_changed = Signal(str)

    PREFERRED_SIZE = QSize(920, 600)
    MINIMUM_SIZE = QSize(640, 400)
    COLUMNS = ("Date", "Start", "End", "Project", "Task", "Hours", "Notes", "Source")

    def __init__(
        self,
        database: DatabaseManager,
        projects: list[str],
        project_tasks: dict[str, list[str]] | None = None,
        note_history_provider: Callable[[date], dict] | None = None,
        reference_date: date | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Logged Entries")
        self.setMinimumSize(self.MINIMUM_SIZE)
        available = available_screen_size(self, parent)
        self.resize(
            fit_dialog_size(self.PREFERRED_SIZE, self.MINIMUM_SIZE, available)
            if available is not None
            else self.PREFERRED_SIZE
        )
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.database = database
        self._projects = list(projects)
        self._project_tasks = dict(project_tasks or {})
        self._note_history_provider = note_history_provider
        self._reference_date = reference_date
        self._records: list[ActivityRecord] = []
        # True once anything was written; the caller re-exports when set.
        self.changed = False

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(10)

        title = QLabel("Logged entries")
        title.setObjectName("Title")
        root.addWidget(title)
        subtitle = QLabel(
            "Correct the project, task or notes of an entry, or delete it. "
            "Deleting a captured entry returns its whole interval to Pending review."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        range_row = QHBoxLayout()
        range_row.setSpacing(8)
        self.from_edit = QDateEdit()
        self.from_edit.setCalendarPopup(True)
        self.from_edit.setDisplayFormat("M/d/yyyy")
        self.to_edit = QDateEdit()
        self.to_edit.setCalendarPopup(True)
        self.to_edit.setDisplayFormat("M/d/yyyy")
        this_week = QPushButton("This week")
        this_week.setAutoDefault(False)
        this_week.clicked.connect(self.reset_to_this_week)
        range_row.addWidget(QLabel("From"))
        range_row.addWidget(self.from_edit)
        range_row.addWidget(QLabel("To"))
        range_row.addWidget(self.to_edit)
        range_row.addWidget(this_week)
        range_row.addStretch()
        root.addLayout(range_row)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSortingEnabled(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(
            self.COLUMNS.index("Notes"), QHeaderView.ResizeMode.Stretch
        )
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.cellDoubleClicked.connect(lambda _row, _column: self.edit_selected())
        root.addWidget(self.table, stretch=1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        buttons = QHBoxLayout()
        self.edit_button = QPushButton("Edit…")
        self.edit_button.setAutoDefault(False)
        self.edit_button.clicked.connect(self.edit_selected)
        self.delete_button = QPushButton("Delete…")
        self.delete_button.setAutoDefault(False)
        self.delete_button.clicked.connect(self.delete_selected)
        self.close_button = QPushButton("Close")
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.accept)
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch()
        buttons.addWidget(self.close_button)
        root.addLayout(buttons)

        self.from_edit.dateChanged.connect(lambda _date: self.reload())
        self.to_edit.dateChanged.connect(lambda _date: self.reload())
        self.reset_to_this_week()

    def selected_range(self) -> tuple[date, date]:
        return self.from_edit.date().toPython(), self.to_edit.date().toPython()

    def selected_record(self) -> ActivityRecord | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        return self._records[rows[0].row()]

    def reset_to_this_week(self) -> None:
        today = self._reference_date or datetime.now().astimezone().date()
        saturday, friday = DatabaseManager.week_bounds(today)
        for edit, value in ((self.from_edit, saturday), (self.to_edit, friday)):
            edit.blockSignals(True)
            edit.setDate(QDate(value.year, value.month, value.day))
            edit.blockSignals(False)
        self.reload()

    def reload(self, select_id: int | None = None) -> None:
        start, end = self.selected_range()
        if start > end:
            self._records = []
            self._fill_table()
            self._set_status("From must be on or before To.", error=True)
            return
        self._records = self.database.list_activities(start, end)
        self._fill_table(select_id)

    def edit_selected(self) -> None:
        record = self.selected_record()
        if record is None:
            return
        history = (
            self._note_history_provider(record.start_time.date())
            if self._note_history_provider is not None
            else {}
        )
        dialog = EntryEditDialog(
            record, self._projects, self._project_tasks, history, parent=self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.apply_edit(record, dialog.project(), dialog.task(), dialog.notes())

    def apply_edit(
        self, record: ActivityRecord, project: str, task: str, notes: str
    ) -> bool:
        if (project, task, notes) == (record.project, record.task, record.notes):
            self._set_status("No changes to save.")
            return False
        try:
            self.database.update_activity_details(record.id, project, task, notes)
        except Exception as exc:
            self._set_status(f"Could not update the entry: {exc}", error=True)
            self.reload(select_id=record.id)
            return False
        self.changed = True
        self.entry_changed.emit(
            f"Edited activity id={record.id}: project {record.project!r} -> {project!r}, "
            f"task {record.task!r} -> {task!r}, notes {record.notes!r} -> {notes!r}"
        )
        self.reload(select_id=record.id)
        self._set_status("Entry updated")
        return True

    def delete_selected(self) -> None:
        record = self.selected_record()
        if record is None:
            return
        text, informative = self.delete_confirmation(record)
        if not self._ask_delete_confirmation(text, informative):
            return
        try:
            deleted = self.database.delete_activity(record.id)
        except Exception as exc:
            self._set_status(f"Could not delete the entry: {exc}", error=True)
            self.reload()
            return
        self.changed = True
        reverted = record.interval_id is not None
        self.entry_changed.emit(
            f"Deleted {_entries(deleted)} starting with activity id={record.id}"
            + (f"; interval id={record.interval_id} returned to pending" if reverted else "")
        )
        self.reload()
        message = f"{_entries(deleted)} deleted"
        if reverted:
            message += "; 1 interval returned to review"
        self._set_status(message)

    def delete_confirmation(self, record: ActivityRecord) -> tuple[str, str]:
        """Return the (text, informative text) for the delete confirmation."""
        span = f"{_day(record.start_time)}, {_clock(record.start_time)}–{_clock(record.end_time)}"
        if record.interval_id is None:
            return (
                "Delete this entry?",
                f"{record.project} · {span}\n\nThe entry will be removed. "
                "This cannot be undone.",
            )
        count = self._interval_row_count(record.interval_id)
        if count == 1:
            what = "This entry is the only one logged for that interval and will be deleted."
        else:
            what = (
                f"That interval was split across {count} entries; all {count} "
                "will be deleted."
            )
        return (
            f"Delete {_entries(count)}?",
            f"{record.project} was logged for the capture interval {span}. {what}\n\n"
            "The interval returns to Pending review so you can log it again.",
        )

    def _interval_row_count(self, interval_id: int) -> int:
        # Rows of one interval share its start time, so they are all loaded.
        return sum(1 for item in self._records if item.interval_id == interval_id)

    def _ask_delete_confirmation(self, text: str, informative: str) -> bool:
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Icon.Warning)
        message.setWindowTitle("Delete Entry")
        message.setText(text)
        message.setInformativeText(informative)
        delete_button = message.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
        message.addButton(QMessageBox.StandardButton.Cancel)
        message.setDefaultButton(QMessageBox.StandardButton.Cancel)
        message.exec()
        return message.clickedButton() == delete_button

    def _fill_table(self, select_id: int | None = None) -> None:
        self.table.setRowCount(len(self._records))
        select_row = -1
        for row, record in enumerate(self._records):
            values = (
                _day(record.start_time),
                _clock(record.start_time),
                _clock(record.end_time),
                record.project,
                record.task,
                f"{record.duration_minutes / 60.0:.2f}",
                record.notes,
                record.source.title(),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                if column == self.COLUMNS.index("Hours"):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if column == self.COLUMNS.index("Notes"):
                    item.setToolTip(value)
                self.table.setItem(row, column, item)
            if record.id == select_id:
                select_row = row
        self.table.clearSelection()
        if select_row >= 0:
            self.table.selectRow(select_row)
        hours = sum(record.duration_minutes for record in self._records) / 60.0
        self._set_status(f"{_entries(len(self._records))} · {hours:.2f} h")
        self._update_buttons()

    def _update_buttons(self) -> None:
        has_selection = self.selected_record() is not None
        self.edit_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)

    def _set_status(self, message: str, error: bool = False) -> None:
        self.status_label.setText(message)
        self.status_label.setStyleSheet(ERROR_STYLE if error else "")
