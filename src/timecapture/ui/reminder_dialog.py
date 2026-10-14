from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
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
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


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
    save_requested = Signal(list, dict)
    save_and_end_day_requested = Signal(list, dict)
    skip_requested = Signal()
    skip_remaining_requested = Signal()
    add_project_requested = Signal()
    cancelled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Time Capture")
        self.setMinimumSize(760, 480)
        self.resize(900, 580)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._action_in_progress = False
        self._projects: list[str] = []
        self._last_context: dict[str, str] = {}
        self._pending_count = 1
        self._note_values: dict[str, str] = {}
        self._note_edits: dict[str, QComboBox] = {}
        self._note_blocks: dict[str, QFrame] = {}
        self._empty_notes_hint: QLabel | None = None
        self._note_history: dict[str, list[str]] = {}
        self._project_rows: dict[str, _ProjectRow] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        header.setSpacing(14)
        header_text = QVBoxLayout()
        header_text.setSpacing(3)
        title = QLabel("What have you been working on?")
        title.setObjectName("Title")
        header_text.addWidget(title)
        self.interval_label = QLabel("")
        self.interval_label.setObjectName("Subtitle")
        header_text.addWidget(self.interval_label)
        header.addLayout(header_text, 1)
        self.queue_label = QLabel("1 interval to review")
        self.queue_label.setObjectName("QueuePill")
        self.queue_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.queue_label, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        # Two-pane body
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

        self.project_scroll = QScrollArea()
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
        notes_title = QLabel("Notes (optional)")
        notes_title.setObjectName("SectionTitle")
        notes_header.addWidget(notes_title)
        notes_header.addStretch()
        self.same_last_button = QPushButton("Same as Last")
        self.same_last_button.setObjectName("Secondary")
        self.same_last_button.setToolTip("Copy previous projects and their notes")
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
        body.addWidget(right_card, 1)
        root.addLayout(body, 1)

        # Footer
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
            f"{date_text} · {start_text} – {end_text} · {elapsed} minutes"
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
            self.skip_remaining_button.setVisible(False)
        else:
            self.queue_label.setText(f"{self._pending_count} intervals to review")
            self.skip_remaining_button.setText(f"Skip Remaining ({self._pending_count})")
            self.skip_remaining_button.setVisible(True)
        # Save remains the single primary action. Queue advancement behavior is unchanged.
        self.save_button.setText("Save")

    def selected_projects(self) -> list[str]:
        return [
            project for project in self._projects
            if project in self._project_rows and self._project_rows[project].is_checked()
        ]

    def notes_by_project(self) -> dict[str, str]:
        self._sync_note_values()
        return {
            project: self._note_values.get(project, "").strip()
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
        targets = {item.casefold() for item in self._last_context}
        for project, row in self._project_rows.items():
            row.checkbox.blockSignals(True)
            row.set_checked(project.casefold() in targets)
            row.checkbox.blockSignals(False)
            row.setProperty("selected", row.is_checked())
            row.style().unpolish(row)
            row.style().polish(row)

        last_by_key = {project.casefold(): note for project, note in self._last_context.items()}
        self._note_values = {
            project: last_by_key.get(project.casefold(), "")
            for project in self.selected_projects()
        }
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
        selected_keys = {name.casefold() for name in selected}
        for project, row in self._project_rows.items():
            row.checkbox.blockSignals(True)
            row.set_checked(project.casefold() in selected_keys)
            row.checkbox.blockSignals(False)
            row.setProperty("selected", row.is_checked())
            row.style().unpolish(row)
            row.style().polish(row)
        self._rebuild_note_fields()
        self._update_selected_count()
        self._update_save_state()

    def _clear_layout(self, layout: QVBoxLayout) -> None:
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
        # Project selection is a hot path during normal use.  Do not rebuild the
        # entire notes pane for every checkbox click; doing so recreates all
        # combo boxes, completers and same-day note chips and can make Qt feel
        # unresponsive as the pane grows.  Add/remove only the affected project.
        if checked:
            self._add_note_field(project)
        else:
            self._remove_note_field(project)
        self._update_selected_count()
        self._update_save_state()

    def _update_selected_count(self) -> None:
        count = len(self.selected_projects())
        self.selected_count_label.setText(f"{count} selected")

    def _sync_note_values(self) -> None:
        for project, edit in self._note_edits.items():
            self._note_values[project] = edit.currentText()

    def _clear_notes_layout(self) -> None:
        self._clear_layout(self.notes_layout)
        self._note_edits = {}
        self._note_blocks = {}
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

        edit = QComboBox()
        edit.setEditable(True)
        edit.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        edit.setMaxVisibleItems(12)
        edit.setMinimumHeight(44)
        edit.setAccessibleName(f"Note for {project}")
        options = self._history_for_project(project)
        edit.addItems(options)
        line_edit = edit.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("Select a note, type a new one, or leave blank")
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
        block_layout.addWidget(edit)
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
            block_layout.addLayout(history_line)

        self._note_blocks[project] = block
        return block

    def _show_empty_notes_hint(self) -> None:
        if self._empty_notes_hint is not None:
            return
        hint = QLabel("Select a project to add an optional note.")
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
        # Keep one stretch at the bottom of the scroll content.
        self.notes_layout.insertWidget(max(0, self.notes_layout.count() - 1), block)

    def _remove_note_field(self, project: str) -> None:
        edit = self._note_edits.pop(project, None)
        if edit is not None:
            self._note_values[project] = edit.currentText()
        block = self._note_blocks.pop(project, None)
        if block is not None:
            self.notes_layout.removeWidget(block)
            block.deleteLater()
        if not self._note_blocks:
            self._show_empty_notes_hint()

    def _rebuild_note_fields(self) -> None:
        # Full rebuilds are reserved for prepare/refresh/Same as Last.  Normal
        # checkbox clicks use the incremental add/remove path above.
        self._clear_notes_layout()
        self.notes_layout.addStretch(1)
        selected = self.selected_projects()
        if not selected:
            self._show_empty_notes_hint()
            return
        for project in selected:
            self._add_note_field(project)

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
