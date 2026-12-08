from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .layout_util import available_screen_size, fit_dialog_size
from .scrolling import ScrollSafeComboBox, WorkFirstProjectScroll


class _ProjectRow(QFrame):
    toggled = Signal(str, bool)

    def __init__(self, project: str, parent=None) -> None:
        super().__init__(parent)
        self.project = project
        self.setObjectName("ProjectRow")
        self.setProperty("selected", False)
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 3, 10, 3)
        self.checkbox = QCheckBox(project)
        self.checkbox.setAccessibleName(f"Select project {project}")
        self.checkbox.toggled.connect(self._on_toggled)
        layout.addWidget(self.checkbox, 1)

    def _on_toggled(self, checked: bool) -> None:
        self.setProperty("selected", checked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
        self.toggled.emit(self.project, checked)

    def set_checked(self, checked: bool) -> None:
        self.checkbox.setChecked(checked)

    def is_checked(self) -> bool:
        return self.checkbox.isChecked()


class ReminderDialog(QDialog):
    save_requested = Signal(list, dict, float)
    save_and_end_day_requested = Signal(list, dict, float)
    skip_requested = Signal()
    skip_remaining_requested = Signal()
    add_project_requested = Signal()
    navigate_requested = Signal(int)
    cancelled = Signal()

    PREFERRED_SIZE = QSize(900, 580)
    MINIMUM_SIZE = QSize(760, 480)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Time Capture")
        # 580 px plus a title bar is taller than a 1366x768 @125% screen.
        self.setMinimumSize(self.MINIMUM_SIZE)
        available = available_screen_size(self, parent)
        self.resize(
            fit_dialog_size(self.PREFERRED_SIZE, self.MINIMUM_SIZE, available)
            if available is not None
            else self.PREFERRED_SIZE
        )
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._action_in_progress = False
        self._projects: list[str] = []
        self._last_context: dict[str, tuple[str, str]] = {}
        self._pending_count = 1
        self._elapsed_minutes = 30.0
        self._project_tasks: dict[str, list[str]] = {}
        self._task_values: dict[str, str] = {}
        self._task_edits: dict[str, QComboBox] = {}
        self._note_values: dict[tuple[str, str], str] = {}
        self._note_edits: dict[str, QComboBox] = {}
        self._note_blocks: dict[str, QFrame] = {}
        self._note_content_layouts: dict[str, QVBoxLayout] = {}
        self._empty_notes_hint: QLabel | None = None
        self._note_history: dict[str, dict[str, list[str]]] = {}
        self._project_rows: dict[str, _ProjectRow] = {}
        self._interval_id: int | None = None
        self._queue_position: tuple[int, int] = (1, 1)
        self._drafts: dict[int, dict] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        # Title row: heading on the left, queue pill on the right.
        header = QVBoxLayout()
        header.setSpacing(4)
        header_top = QHBoxLayout()
        header_top.setSpacing(14)
        title = QLabel("What have you been working on?")
        title.setObjectName("Title")
        header_top.addWidget(title, 0, Qt.AlignmentFlag.AlignTop)
        header_top.addStretch(1)
        self.queue_label = QLabel("1 interval to review")
        self.queue_label.setObjectName("QueuePill")
        self.queue_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_top.addWidget(self.queue_label, 0, Qt.AlignmentFlag.AlignTop)
        header.addLayout(header_top)

        # The interval text gets its own full-width row. Sharing a row with the
        # queue controls cannot work at the dialog's minimum width with Segoe UI
        # metrics on Windows: whichever widget loses the squeeze clips its text.
        self.interval_label = QLabel("")
        self.interval_label.setObjectName("Subtitle")
        self.interval_label.setWordWrap(True)
        self.interval_label.setMinimumWidth(0)
        self.interval_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        header.addWidget(self.interval_label)

        # Queue navigation sits on its own compact row underneath.
        nav_row = QHBoxLayout()
        nav_row.setSpacing(6)
        self.prev_button = QPushButton("‹")
        self.prev_button.setObjectName("QueueNav")
        self.prev_button.setToolTip("Previous pending")
        self.prev_button.setAccessibleName("Previous pending")
        self.prev_button.clicked.connect(lambda: self._navigate(-1))
        self.position_label = QLabel("1 of 1")
        self.position_label.setObjectName("Muted")
        self.next_button = QPushButton("›")
        self.next_button.setObjectName("QueueNav")
        self.next_button.setToolTip("Next pending")
        self.next_button.setAccessibleName("Next pending")
        self.next_button.clicked.connect(lambda: self._navigate(1))
        for button in (self.prev_button, self.next_button):
            button.setFixedWidth(30)
            button.setAutoDefault(False)
        nav_row.addWidget(self.prev_button)
        nav_row.addWidget(self.position_label)
        nav_row.addWidget(self.next_button)
        nav_row.addStretch(1)
        header.addLayout(nav_row)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(14)

        left_card = QFrame()
        left_card.setObjectName("PaneCard")
        left_card.setMinimumWidth(310)
        left_card.setMaximumWidth(360)
        left = QVBoxLayout(left_card)
        left.setContentsMargins(16, 15, 16, 15)
        left.setSpacing(10)

        project_header = QHBoxLayout()
        project_title = QLabel("Projects")
        project_title.setObjectName("SectionTitle")
        self.selected_count_label = QLabel("0 selected")
        self.selected_count_label.setObjectName("Muted")
        project_header.addWidget(project_title)
        project_header.addStretch()
        project_header.addWidget(self.selected_count_label)
        left.addLayout(project_header)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter projects")
        self.search_edit.setAccessibleName("Filter projects")
        self.search_edit.setMinimumHeight(44)
        self.search_edit.textChanged.connect(self._filter_projects)
        left.addWidget(self.search_edit)

        self.project_scroll = WorkFirstProjectScroll()
        self.project_scroll.setWidgetResizable(True)
        self.project_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.project_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.project_widget = QWidget()
        self.project_layout = QVBoxLayout(self.project_widget)
        self.project_layout.setContentsMargins(0, 0, 0, 0)
        self.project_layout.setSpacing(4)
        self.project_layout.addStretch(1)
        self.project_scroll.setWidget(self.project_widget)
        left.addWidget(self.project_scroll, 1)

        add_project = QPushButton("+ Add Project")
        add_project.setObjectName("Dashed")
        add_project.setMinimumHeight(44)
        add_project.clicked.connect(self.add_project_requested.emit)
        left.addWidget(add_project)
        body.addWidget(left_card)

        right_card = QFrame()
        right_card.setObjectName("PaneCard")
        right = QVBoxLayout(right_card)
        right.setContentsMargins(16, 15, 16, 15)
        right.setSpacing(10)

        notes_header = QHBoxLayout()
        notes_title = QLabel("Work details")
        notes_title.setObjectName("SectionTitle")
        notes_header.addWidget(notes_title)
        notes_header.addStretch()
        self.same_last_button = QPushButton("Same as Last")
        self.same_last_button.setObjectName("Secondary")
        self.same_last_button.setToolTip("Copy previous projects, tasks, and notes")
        self.same_last_button.setMinimumHeight(40)
        self.same_last_button.clicked.connect(self.select_last_projects)
        notes_header.addWidget(self.same_last_button)
        right.addLayout(notes_header)

        self.notes_scroll = QScrollArea()
        self.notes_scroll.setWidgetResizable(True)
        self.notes_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.notes_widget = QWidget()
        self.notes_layout = QVBoxLayout(self.notes_widget)
        self.notes_layout.setContentsMargins(0, 0, 0, 0)
        self.notes_layout.setSpacing(10)
        self.notes_scroll.setWidget(self.notes_widget)
        right.addWidget(self.notes_scroll, 1)
        # After a project is chosen, wheel motion over the project pane can
        # reach long Task/Note blocks. Shift+wheel still browses projects.
        self.project_scroll.wheel_target = self.notes_scroll
        body.addWidget(right_card, 1)
        root.addLayout(body, 1)

        exclusion = QHBoxLayout()
        exclusion.setSpacing(10)
        self.exclude_checkbox = QCheckBox("Exclude non-worked time")
        self.exclude_checkbox.setAccessibleName("Exclude non-worked time")
        self.exclude_checkbox.toggled.connect(self._update_exclusion_state)
        exclusion.addWidget(self.exclude_checkbox)
        self.exclude_minutes = QSpinBox()
        self.exclude_minutes.setRange(1, 29)
        self.exclude_minutes.setValue(15)
        self.exclude_minutes.setSuffix(" min")
        self.exclude_minutes.setSingleStep(5)
        self.exclude_minutes.setAccessibleName("Minutes away")
        self.exclude_minutes.setMinimumHeight(38)
        self.exclude_minutes.valueChanged.connect(self._update_logged_time)
        exclusion.addWidget(self.exclude_minutes)
        self.worked_label = QLabel("30 min logged")
        self.worked_label.setObjectName("Muted")
        exclusion.addWidget(self.worked_label)
        exclusion.addStretch()
        root.addLayout(exclusion)
        self._update_exclusion_state(False)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        skip = QPushButton("Skip This")
        skip.setObjectName("Tertiary")
        skip.clicked.connect(self._skip)
        self.skip_remaining_button = QPushButton("Skip Remaining…")
        self.skip_remaining_button.setObjectName("TertiaryWarning")
        self.skip_remaining_button.setToolTip("Skip all intervals that are still pending")
        self.skip_remaining_button.clicked.connect(self._skip_remaining)
        review_later = QPushButton("Review Later")
        review_later.setObjectName("Tertiary")
        review_later.clicked.connect(self._cancel)
        footer.addWidget(skip)
        footer.addWidget(self.skip_remaining_button)
        footer.addWidget(review_later)
        footer.addStretch(1)

        self.end_day_button = QPushButton("Save & End Day")
        self.end_day_button.setObjectName("Secondary")
        self.end_day_button.setMinimumHeight(48)
        self.end_day_button.clicked.connect(self._save_and_end_day)
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("Primary")
        self.save_button.setMinimumHeight(48)
        self.save_button.setMinimumWidth(120)
        self.save_button.setDefault(True)
        self.save_button.setAutoDefault(True)
        self.save_button.clicked.connect(self._save)
        footer.addWidget(self.end_day_button)
        footer.addWidget(self.save_button)
        root.addLayout(footer)

        self._populate_projects([])
        self._rebuild_note_fields()
        self._update_save_state()
        self._update_navigation_state()

    def prepare(
        self,
        start_time: datetime,
        end_time: datetime,
        projects: list[str],
        last_context: dict[str, str] | dict[str, tuple[str, str]],
        pending_count: int,
        note_history: dict | None = None,
        project_tasks: dict[str, list[str]] | None = None,
        queue_position: tuple[int, int] = (1, 1),
        interval_id: int | None = None,
    ) -> None:
        # Keep whatever was entered for the interval being replaced.
        self.save_draft()
        self._interval_id = interval_id
        self._action_in_progress = False
        self._projects = projects
        self._last_context = self._normalize_last_context(last_context)
        self._project_tasks = dict(project_tasks or {})
        self._task_values = {}
        self._task_edits = {}
        self._note_values = {}
        self._note_history = self._normalize_note_history(note_history or {})
        elapsed = max(0, round((end_time - start_time).total_seconds() / 60))
        self._elapsed_minutes = max(0.0, (end_time - start_time).total_seconds() / 60.0)
        max_excluded = max(0, int(self._elapsed_minutes - 0.00001))
        # Leave at least some work time; fully non-worked intervals use Skip This.
        if max_excluded >= self._elapsed_minutes:
            max_excluded -= 1
        self.exclude_checkbox.blockSignals(True)
        self.exclude_checkbox.setChecked(False)
        self.exclude_checkbox.setEnabled(max_excluded >= 1)
        self.exclude_checkbox.blockSignals(False)
        self.exclude_minutes.setRange(1, max(1, max_excluded))
        self.exclude_minutes.setValue(min(15, max(1, max_excluded)))
        self._update_exclusion_state(False)
        # Non-breaking spaces keep "10:30 AM" and "Dec 30" whole when the
        # label wraps, so it breaks only between the parts.
        nbsp = "\u00a0"
        start_text = start_time.strftime("%I:%M %p").lstrip("0").replace(" ", nbsp)
        end_text = end_time.strftime("%I:%M %p").lstrip("0").replace(" ", nbsp)
        date_text = start_time.strftime("%a, %b %d").replace(" 0", " ").replace(" ", nbsp)
        self.interval_label.setText(
            f"{date_text} · {start_text}{nbsp}– {end_text} · {elapsed}{nbsp}minutes"
        )
        self.search_edit.clear()
        self._populate_projects(projects)
        self._rebuild_note_fields()
        self.same_last_button.setEnabled(bool(last_context))
        self.update_pending_count(pending_count)
        self.set_queue_position(queue_position)
        self._update_save_state()
        if interval_id is not None and interval_id in self._drafts:
            self.restore_draft(self._drafts[interval_id])

    @staticmethod
    def _normalize_last_context(
        context: dict[str, str] | dict[str, tuple[str, str]]
    ) -> dict[str, tuple[str, str]]:
        normalized: dict[str, tuple[str, str]] = {}
        for project, value in context.items():
            if isinstance(value, tuple):
                task, note = value
            else:
                task, note = "", value
            normalized[project] = (str(task or ""), str(note or ""))
        return normalized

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

    def update_pending_count(self, pending_count: int) -> None:
        self._pending_count = max(1, pending_count)
        if self._pending_count == 1:
            self.queue_label.setText("1 interval to review")
            self.skip_remaining_button.setVisible(False)
        else:
            self.queue_label.setText(f"{self._pending_count} intervals to review")
            self.skip_remaining_button.setText(f"Skip Remaining ({self._pending_count})")
            self.skip_remaining_button.setVisible(True)
        self.save_button.setText("Save")

    def _sync_counter_width(self) -> None:
        """Keep the counter wide enough for its own text at the real font size.

        A stylesheet applied after construction changes the font metrics, so a
        width taken from ``sizeHint()`` at build time can be too small and the
        counter clips ("10 of 12" needs more room on Segoe UI than on macOS).
        """
        metrics = self.position_label.fontMetrics()
        self.position_label.setMinimumWidth(
            metrics.horizontalAdvance(self.position_label.text()) + 8
        )

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        self._sync_counter_width()

    def set_queue_position(self, queue_position: tuple[int, int]) -> None:
        position, total = queue_position
        self._queue_position = (max(1, position), max(1, total))
        self.position_label.setText(f"{self._queue_position[0]} of {self._queue_position[1]}")
        self._sync_counter_width()
        self._update_navigation_state()

    def _update_navigation_state(self) -> None:
        position, total = self._queue_position
        idle = not self._action_in_progress
        self.prev_button.setEnabled(idle and position > 1)
        self.next_button.setEnabled(idle and position < total)

    def _navigate(self, direction: int) -> None:
        if self._action_in_progress:
            return
        self.navigate_requested.emit(direction)

    def save_draft(self) -> None:
        """Remember the form for the interval on screen, keyed by its id."""
        if self._interval_id is None:
            return
        self._sync_note_values()
        self._drafts[self._interval_id] = {
            "projects": self.selected_projects(),
            "tasks": dict(self._task_values),
            "notes": dict(self._note_values),
            "exclude": self.exclude_checkbox.isChecked(),
            "exclude_minutes": self.exclude_minutes.value(),
        }

    def restore_draft(self, draft: dict) -> None:
        self._task_values = dict(draft.get("tasks", {}))
        self._note_values = dict(draft.get("notes", {}))
        self._apply_checked_projects({name.casefold() for name in draft.get("projects", [])})
        self._rebuild_note_fields()
        self._update_selected_count()
        self.exclude_checkbox.setChecked(
            bool(draft.get("exclude")) and self.exclude_checkbox.isEnabled()
        )
        self.exclude_minutes.setValue(int(draft.get("exclude_minutes", self.exclude_minutes.value())))
        self._update_exclusion_state(self.exclude_checkbox.isChecked())
        self._update_save_state()

    def discard_draft(self, interval_id: int | None) -> None:
        if interval_id is None:
            return
        self._drafts.pop(interval_id, None)
        if interval_id == self._interval_id:
            # The form now belongs to a resolved interval; never re-save it.
            self._interval_id = None

    def retain_drafts(self, interval_ids) -> None:
        """Drop drafts for intervals that are no longer pending."""
        keep = set(interval_ids)
        for interval_id in [key for key in self._drafts if key not in keep]:
            del self._drafts[interval_id]

    def selected_projects(self) -> list[str]:
        return [
            project
            for project in self._projects
            if project in self._project_rows and self._project_rows[project].is_checked()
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

    def select_project(self, name: str) -> None:
        for project, row in self._project_rows.items():
            if project.casefold() == name.casefold():
                row.set_checked(True)
                self.project_scroll.ensureWidgetVisible(row)
                return

    def select_last_projects(self) -> None:
        self._sync_note_values()
        self._apply_checked_projects({item.casefold() for item in self._last_context})

        context_by_key = {
            project.casefold(): (task, note)
            for project, (task, note) in self._last_context.items()
        }
        self._task_values = {}
        self._note_values = {}
        for project in self.selected_projects():
            task, note = context_by_key.get(project.casefold(), ("", ""))
            available = self._tasks_for_project(project)
            if task and not any(task.casefold() == item.casefold() for item in available):
                task = ""
            self._task_values[project] = task
            self._note_values[(project, task)] = note

        self._rebuild_note_fields()
        self._update_selected_count()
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
        self._apply_checked_projects({name.casefold() for name in selected})
        self._rebuild_note_fields()
        self._update_selected_count()
        self._update_save_state()

    def _apply_checked_projects(self, selected_keys: set[str]) -> None:
        """Check exactly the rows whose casefolded name is in ``selected_keys``."""
        for project, row in self._project_rows.items():
            row.checkbox.blockSignals(True)
            row.set_checked(project.casefold() in selected_keys)
            row.checkbox.blockSignals(False)
            row.setProperty("selected", row.is_checked())
            row.style().unpolish(row)
            row.style().polish(row)

    def _clear_layout(self, layout: QVBoxLayout | QHBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child = item.layout()
            if child is not None:
                self._clear_layout(child)  # type: ignore[arg-type]

    def _populate_projects(self, projects: list[str]) -> None:
        self._clear_layout(self.project_layout)
        self._project_rows = {}
        for project in projects:
            row = _ProjectRow(project)
            row.toggled.connect(self._project_toggled)
            self.project_layout.addWidget(row)
            self._project_rows[project] = row
        self.project_layout.addStretch(1)
        self._update_selected_count()

    def _filter_projects(self, text: str) -> None:
        query = text.strip().casefold()
        for project, row in self._project_rows.items():
            row.setVisible(query in project.casefold())

    def _project_toggled(self, project: str, checked: bool) -> None:
        if checked:
            self._add_note_field(project)
            QTimer.singleShot(
                0, lambda name=project: self._show_work_field(name)
            )
        else:
            self._remove_note_field(project)
        self._update_selected_count()
        self._update_save_state()

    def _show_work_field(self, project: str) -> None:
        field = self._task_edits.get(project) or self._note_edits.get(project)
        if field is not None:
            self.notes_scroll.ensureWidgetVisible(field, 0, 20)

    def _update_selected_count(self) -> None:
        count = len(self.selected_projects())
        self.selected_count_label.setText(f"{count} selected")

    def _sync_note_values(self) -> None:
        for project, edit in self._note_edits.items():
            task = self._task_values.get(project, "")
            self._note_values[(project, task)] = edit.currentText()

    def _clear_notes_layout(self) -> None:
        self._clear_layout(self.notes_layout)
        self._note_edits = {}
        self._task_edits = {}
        self._note_blocks = {}
        self._note_content_layouts = {}
        self._empty_notes_hint = None

    def _build_note_block(self, project: str) -> QFrame:
        block = QFrame()
        block.setObjectName("NoteBlock")
        block_layout = QVBoxLayout(block)
        block_layout.setContentsMargins(12, 10, 12, 10)
        block_layout.setSpacing(7)

        label = QLabel(project)
        label.setObjectName("ProjectName")
        block_layout.addWidget(label)

        tasks = self._tasks_for_project(project)
        if tasks:
            task_label = QLabel("Task")
            task_label.setObjectName("Caption")
            block_layout.addWidget(task_label)
            task_edit = ScrollSafeComboBox()
            task_edit.setMinimumHeight(44)
            task_edit.setAccessibleName(f"Task for {project}")
            task_edit.addItem("Select task…", "")
            for task in tasks:
                task_edit.addItem(task, task)
            current_task = self._task_values.get(project, "")
            selected_index = 0
            for index in range(1, task_edit.count()):
                if task_edit.itemText(index).casefold() == current_task.casefold():
                    selected_index = index
                    break
            task_edit.setCurrentIndex(selected_index)
            self._task_values[project] = task_edit.currentData() or ""
            task_edit.currentIndexChanged.connect(
                lambda _index, project_name=project, combo=task_edit: self._task_changed(
                    project_name, str(combo.currentData() or "")
                )
            )
            block_layout.addWidget(task_edit)
            self._task_edits[project] = task_edit
        else:
            self._task_values[project] = ""

        note_content = QVBoxLayout()
        note_content.setContentsMargins(0, 0, 0, 0)
        note_content.setSpacing(7)
        block_layout.addLayout(note_content)
        self._note_content_layouts[project] = note_content
        self._build_note_controls(project)

        self._note_blocks[project] = block
        return block

    def _build_note_controls(self, project: str) -> None:
        layout = self._note_content_layouts[project]
        self._clear_layout(layout)
        task = self._task_values.get(project, "")

        note_label = QLabel("Note (optional)")
        note_label.setObjectName("Caption")
        layout.addWidget(note_label)

        edit = ScrollSafeComboBox()
        edit.setEditable(True)
        edit.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        edit.setMaxVisibleItems(12)
        edit.setMinimumHeight(44)
        edit.setAccessibleName(f"Note for {project}")
        options = self._history_for_project_task(project, task)
        edit.addItems(options)
        line_edit = edit.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("Select a note, type a new one, or leave blank")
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
        layout.addWidget(edit)
        self._note_edits[project] = edit

        if options:
            history_line = QHBoxLayout()
            history_line.setSpacing(6)
            today_label = QLabel("Today:")
            today_label.setObjectName("Caption")
            history_line.addWidget(today_label)

            chip_scroll = QScrollArea()
            chip_scroll.setWidgetResizable(True)
            chip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            chip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            chip_scroll.setFixedHeight(38)
            chip_host = QWidget()
            chip_row = QHBoxLayout(chip_host)
            chip_row.setContentsMargins(0, 0, 0, 0)
            chip_row.setSpacing(6)
            for note in options:
                display_note = note if len(note) <= 30 else note[:29].rstrip() + "…"
                chip = QPushButton(display_note)
                chip.setObjectName("Chip")
                chip.setToolTip(note)
                chip.setAccessibleName(f"Use note for {project}: {note}")
                chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                chip.clicked.connect(
                    lambda _checked=False, combo=edit, value=note: combo.setCurrentText(value)
                )
                chip_row.addWidget(chip)
            chip_row.addStretch(1)
            chip_scroll.setWidget(chip_host)
            history_line.addWidget(chip_scroll, 1)
            layout.addLayout(history_line)

    def _task_changed(self, project: str, task: str) -> None:
        old_task = self._task_values.get(project, "")
        old_edit = self._note_edits.get(project)
        if old_edit is not None:
            self._note_values[(project, old_task)] = old_edit.currentText()
        self._task_values[project] = task
        self._build_note_controls(project)
        self._update_save_state()
        QTimer.singleShot(0, lambda name=project: self._show_work_field(name))

    def _show_empty_notes_hint(self) -> None:
        if self._empty_notes_hint is not None:
            return
        hint = QLabel("Select a project to choose a task (when available) and add an optional note.")
        hint.setObjectName("Subtitle")
        hint.setWordWrap(True)
        self._empty_notes_hint = hint
        self.notes_layout.insertWidget(max(0, self.notes_layout.count() - 1), hint)

    def _remove_empty_notes_hint(self) -> None:
        if self._empty_notes_hint is None:
            return
        self.notes_layout.removeWidget(self._empty_notes_hint)
        self._empty_notes_hint.deleteLater()
        self._empty_notes_hint = None

    def _add_note_field(self, project: str) -> None:
        if project in self._note_blocks:
            return
        self._remove_empty_notes_hint()
        block = self._build_note_block(project)
        self.notes_layout.insertWidget(max(0, self.notes_layout.count() - 1), block)

    def _remove_note_field(self, project: str) -> None:
        edit = self._note_edits.pop(project, None)
        task = self._task_values.get(project, "")
        if edit is not None:
            self._note_values[(project, task)] = edit.currentText()
        self._task_edits.pop(project, None)
        self._note_content_layouts.pop(project, None)
        block = self._note_blocks.pop(project, None)
        if block is not None:
            self.notes_layout.removeWidget(block)
            block.deleteLater()
        if not self._note_blocks:
            self._show_empty_notes_hint()

    def _rebuild_note_fields(self) -> None:
        self._clear_notes_layout()
        self.notes_layout.addStretch(1)
        selected = self.selected_projects()
        if not selected:
            self._show_empty_notes_hint()
            return
        for project in selected:
            self._add_note_field(project)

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

    def _tasks_complete(self) -> bool:
        for project in self.selected_projects():
            if self._tasks_for_project(project) and not self._task_values.get(project, ""):
                return False
        return True

    def _update_save_state(self) -> None:
        enabled = bool(self.selected_projects()) and self._tasks_complete()
        self.save_button.setEnabled(enabled)
        self.end_day_button.setEnabled(enabled)

    def _update_exclusion_state(self, _enabled: bool) -> None:
        self.exclude_minutes.setVisible(self.exclude_checkbox.isChecked())
        self._update_logged_time()

    def excluded_minutes_value(self) -> float:
        return (
            float(self.exclude_minutes.value())
            if self.exclude_checkbox.isEnabled() and self.exclude_checkbox.isChecked()
            else 0.0
        )

    def _update_logged_time(self, *_args) -> None:
        minutes = max(0.0, self._elapsed_minutes - self.excluded_minutes_value())
        self.worked_label.setText(f"{minutes:g} min to log")

    def _begin_action(self, resolves_interval: bool) -> None:
        self._action_in_progress = True
        self._update_navigation_state()
        if resolves_interval:
            self.discard_draft(self._interval_id)

    def _save(self) -> None:
        projects = self.selected_projects()
        if not projects or not self._tasks_complete():
            return
        notes = self.notes_by_project()
        self._begin_action(resolves_interval=True)
        self.save_requested.emit(projects, notes, self.excluded_minutes_value())

    def _save_and_end_day(self) -> None:
        projects = self.selected_projects()
        if not projects or not self._tasks_complete():
            return
        notes = self.notes_by_project()
        self._begin_action(resolves_interval=True)
        self.save_and_end_day_requested.emit(projects, notes, self.excluded_minutes_value())

    def _skip(self) -> None:
        self._begin_action(resolves_interval=True)
        self.skip_requested.emit()

    def _skip_remaining(self) -> None:
        self.skip_remaining_requested.emit()

    def _cancel(self) -> None:
        self._begin_action(resolves_interval=False)
        self.cancelled.emit()

    def closeEvent(self, event) -> None:
        if not self._action_in_progress:
            self.cancelled.emit()
        event.accept()
