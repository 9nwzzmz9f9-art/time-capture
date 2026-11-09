from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
)

from timecapture.config import ConfigManager
from timecapture.consolidation import ActivityConsolidator
from timecapture.database import DatabaseManager
from timecapture.exporter import ExcelExporter
from timecapture.exclusion import allocate_minutes, worked_minutes
from timecapture.interruption import InterruptionGuard
from timecapture.manual_entry import ManualEntryManager, TimeOverlap
from timecapture.models import ActivityInput
from timecapture.notification_behavior import should_open_reminder_on_notification_click
from timecapture.paths import AppPaths
from timecapture.projects import ProjectManager
from timecapture.reminder import ReminderScheduler
from timecapture.startup import set_start_with_windows
from timecapture.timeline import FixedIntervalTimeline, TimeInterval
from timecapture.ui.add_project_dialog import AddProjectDialog
from timecapture.ui.control_window import ControlWindow
from timecapture.ui.export_dialog import ExportDialog
from timecapture.ui.manual_entry_dialog import ManualEntryDialog
from timecapture.ui.reminder_dialog import ReminderDialog
from timecapture.ui.settings_dialog import SettingsDialog
from timecapture.ui.summary_dialog import SummaryDialog
from timecapture.ui.styles import apply_theme, make_app_icon


MIN_PARTIAL_INTERVAL_MINUTES = 0.1


class TimeCaptureController(QObject):
    state_changed = Signal(str)

    def __init__(
        self,
        app: QApplication,
        paths: AppPaths,
        config: ConfigManager,
        logger: logging.Logger,
    ) -> None:
        super().__init__()
        self.app = app
        self.paths = paths
        self.config = config
        self.logger = logger
        self.state = "idle"
        self.timeline = FixedIntervalTimeline(
            int(self.config.get("reminder_interval_minutes"))
        )
        self._exiting = False
        self._displayed_interval_id: int | None = None
        self._reminder_dialog: ReminderDialog | None = None
        self._add_project_dialog: AddProjectDialog | None = None
        self._settings_dialog: SettingsDialog | None = None
        self._manual_entry_dialog: ManualEntryDialog | None = None

        self.database = DatabaseManager(config.database_path)
        self.projects = ProjectManager(config.project_list_path, self.database)
        self.projects.ensure_workbook()
        self.projects.ensure_tasks_sheet()
        self.project_names = self.projects.sync_to_database()
        self.project_tasks = self.projects.read_tasks()
        self.exporter = ExcelExporter(self.database, config.export_path)
        self.consolidator = ActivityConsolidator(self.database)
        self.manual_entries = ManualEntryManager(self.database)
        self.interruption_guard = InterruptionGuard()

        self.scheduler = ReminderScheduler(self)
        self.scheduler.due.connect(self._on_reminder_due)
        self.scheduler.next_due_changed.connect(self._on_next_due_changed)

        self._prompt_timer = QTimer(self)
        self._prompt_timer.setSingleShot(True)
        self._prompt_timer.timeout.connect(self._attempt_show_pending)

        apply_theme(self.app, str(self.config.get("theme")))
        self.icon = make_app_icon()
        self.app.setWindowIcon(self.icon)

        self.control_window = ControlWindow()
        self.control_window.setWindowIcon(self.icon)
        self.control_window.start_requested.connect(self.start_day)
        self.control_window.pause_requested.connect(self.pause)
        self.control_window.resume_requested.connect(self.resume)
        self.control_window.end_day_requested.connect(self.end_day)
        self.control_window.review_requested.connect(self.review_pending)
        self.control_window.add_project_requested.connect(self.show_add_project)
        self.control_window.manual_time_requested.connect(self.show_manual_entry)
        self.control_window.settings_requested.connect(self.show_settings)
        self.control_window.export_requested.connect(self.show_export_dialog)
        self.control_window.export_week_requested.connect(self.export_this_week)
        self.control_window.summary_requested.connect(self.show_weekly_summary)

        self.tray = QSystemTrayIcon(self.icon, self.app)
        self.tray.setToolTip("Time Capture — Idle")
        self.tray.activated.connect(self._tray_activated)
        self.tray.messageClicked.connect(self._notification_clicked)
        self._build_tray_menu()
        self.tray.show()
        self._update_ui()

    def launch(self, force_minimized: bool = False) -> None:
        minimized = force_minimized or bool(self.config.get("launch_minimized"))
        if not minimized:
            self.show_control_window()
        pending = self.database.pending_interval_count()
        self.logger.info(
            "Application ready. Database=%s ProjectList=%s Export=%s Pending=%s",
            self.config.database_path,
            self.config.project_list_path,
            self.config.export_path,
            pending,
        )
        if pending:
            self._notify(
                "Time Capture",
                f"{pending} interval{'s' if pending != 1 else ''} still need review.",
            )
        QTimer.singleShot(0, self._attempt_deferred_weekly_export)

    def _build_tray_menu(self) -> None:
        menu = QMenu()
        self.open_action = QAction("Open Time Capture", self)
        self.open_action.triggered.connect(self.show_control_window)
        menu.addAction(self.open_action)
        menu.addSeparator()

        self.start_action = QAction("Start Day", self)
        self.start_action.triggered.connect(self.start_day)
        self.pause_action = QAction("Pause", self)
        self.pause_action.triggered.connect(self.pause)
        self.resume_action = QAction("Resume", self)
        self.resume_action.triggered.connect(self.resume)
        self.review_action = QAction("Review Pending", self)
        self.review_action.triggered.connect(self.review_pending)
        menu.addAction(self.start_action)
        menu.addAction(self.pause_action)
        menu.addAction(self.resume_action)
        menu.addAction(self.review_action)
        menu.addSeparator()

        add_project = QAction("Add Project", self)
        add_project.triggered.connect(self.show_add_project)
        add_time = QAction("Add Time", self)
        add_time.triggered.connect(self.show_manual_entry)
        export_week = QAction("Export This Week", self)
        export_week.triggered.connect(self.export_this_week)
        export = QAction("Export…", self)
        export.triggered.connect(self.show_export_dialog)
        open_database = QAction("Open Database Folder", self)
        open_database.triggered.connect(
            lambda: self._open_folder(self.config.database_path.parent)
        )
        open_export = QAction("Open Export Folder", self)
        open_export.triggered.connect(
            lambda: self._open_folder(self.config.export_directory)
        )
        settings = QAction("Settings", self)
        settings.triggered.connect(self.show_settings)
        menu.addAction(add_time)
        menu.addAction(add_project)
        menu.addAction(export_week)
        menu.addAction(export)
        menu.addAction(open_database)
        menu.addAction(open_export)
        menu.addAction(settings)
        menu.addSeparator()

        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.exit_application)
        menu.addAction(exit_action)
        self.tray.setContextMenu(menu)

    def start_day(self) -> None:
        if self.state == "running":
            return
        self.state = "running"
        self.timeline = FixedIntervalTimeline(
            int(self.config.get("reminder_interval_minutes"))
        )
        self.timeline.start(datetime.now().astimezone())
        assert self.timeline.next_boundary is not None
        self.scheduler.schedule_at(self.timeline.next_boundary)
        self._close_reminder()
        self._notify(
            "Day started",
            "The capture clock is running on fixed scheduled intervals.",
        )
        self.logger.info("Day started; next boundary=%s", self.timeline.next_boundary)
        self._update_ui()
        if self.database.pending_interval_count():
            QTimer.singleShot(0, self._attempt_show_pending)

    def pause(self) -> None:
        if self.state != "running":
            return
        now = datetime.now().astimezone()
        self._capture_due_intervals(now)
        partial = self.timeline.pause(now)
        self._queue_partial(partial, "pause")
        self.state = "paused"
        self.scheduler.stop()
        self._prompt_timer.stop()
        self._close_reminder()
        pending = self.database.pending_interval_count()
        self._notify(
            "Paused",
            f"Paused time will not be captured. {pending} interval{'s' if pending != 1 else ''} pending review.",
        )
        self.logger.info("Capture paused")
        self._update_ui()

    def resume(self) -> None:
        if self.state != "paused":
            return
        self.state = "running"
        self.timeline = FixedIntervalTimeline(
            int(self.config.get("reminder_interval_minutes"))
        )
        self.timeline.start(datetime.now().astimezone())
        assert self.timeline.next_boundary is not None
        self.scheduler.schedule_at(self.timeline.next_boundary)
        self._notify("Resumed", "A new fixed capture interval has started.")
        self.logger.info("Capture resumed; next boundary=%s", self.timeline.next_boundary)
        self._update_ui()
        if self.database.pending_interval_count():
            QTimer.singleShot(0, self._attempt_show_pending)

    def end_day(self) -> None:
        """End the day from the tray/control window and preserve the current partial interval."""
        self._finish_day(queue_current_partial=True)

    def _finish_day(
        self, queue_current_partial: bool, skip_pending: bool = False
    ) -> None:
        ended_at = datetime.now().astimezone()
        if self.state == "running":
            self._capture_due_intervals(ended_at)
            partial = self.timeline.stop(ended_at)
            if queue_current_partial:
                self._queue_partial(partial, "end day")
            elif partial is not None:
                self.logger.info(
                    "Discarded active partial interval after Save & End Day: %s to %s",
                    partial.start_time,
                    partial.end_time,
                )
        if skip_pending:
            skipped = self.database.skip_all_pending_intervals()
            self.logger.info("Bulk skipped %s pending intervals while ending day", skipped)
        self.state = "idle"
        self.scheduler.stop()
        self._prompt_timer.stop()
        self._close_reminder()
        self._displayed_interval_id = None
        export_ok = self.export_now(silent=True)
        pending = self.database.pending_interval_count()
        pending_text = (
            "No intervals are pending."
            if pending == 0
            else f"{pending} interval{'s' if pending != 1 else ''} remain pending review."
        )

        weekly_text = ""
        if (
            ended_at.date().weekday() == 4
            and bool(self.config.get("auto_export_weekly_on_friday", True))
        ):
            monday, _ = self.exporter.workweek_range(ended_at.date())
            if pending == 0:
                if self._export_week_for_start(monday, silent=True):
                    self._clear_deferred_weekly_export()
                    weekly_text = " Weekly export created."
                else:
                    self._mark_deferred_weekly_export(monday)
                    weekly_text = " Weekly export is pending because the file could not be written."
            else:
                self._mark_deferred_weekly_export(monday)
                weekly_text = " Weekly export will be created after pending intervals are reviewed."

        if export_ok:
            self._notify(
                "Day ended",
                f"Reminders are off. {pending_text}{weekly_text}",
            )
        else:
            self._notify(
                "Day ended",
                f"Reminders are off. The database is safe; the master Excel file could not update. {pending_text}{weekly_text}",
            )
        self.logger.info(
            "Day ended; pending=%s weekly_auto=%s",
            pending,
            bool(self.config.get("auto_export_weekly_on_friday", True)),
        )
        self._update_ui()

    def _on_reminder_due(self, scheduled_due: datetime | None) -> None:
        if self.state != "running":
            return
        now = datetime.now().astimezone()
        if scheduled_due is not None and now < scheduled_due:
            now = scheduled_due
        created = self._capture_due_intervals(now)
        if self.timeline.next_boundary is not None:
            self.scheduler.schedule_at(self.timeline.next_boundary)
        self._update_ui()
        if created or self.database.pending_interval_count():
            self._attempt_show_pending()

    def _capture_due_intervals(self, now: datetime) -> int:
        intervals = self.timeline.close_due(now)
        for interval in intervals:
            self.database.create_capture_interval(
                interval.start_time, interval.end_time
            )
            self.logger.info(
                "Queued scheduled interval %s to %s",
                interval.start_time,
                interval.end_time,
            )
        if intervals and self._reminder_dialog is not None and self._reminder_dialog.isVisible():
            self._reminder_dialog.update_pending_count(
                self.database.pending_interval_count()
            )
        return len(intervals)

    def _queue_partial(self, interval: TimeInterval | None, reason: str) -> None:
        if interval is None or interval.duration_minutes < MIN_PARTIAL_INTERVAL_MINUTES:
            return
        self.database.create_capture_interval(interval.start_time, interval.end_time)
        self.logger.info(
            "Queued partial interval for %s: %s to %s",
            reason,
            interval.start_time,
            interval.end_time,
        )

    def _attempt_show_pending(self, force: bool = False) -> None:
        pending = self.database.pending_interval_count()
        if pending == 0:
            self._update_ui()
            return
        if self._reminder_dialog is not None and self._reminder_dialog.isVisible():
            self._reminder_dialog.update_pending_count(pending)
            return
        if not force and self.state != "running":
            return
        if not force:
            decision = self.interruption_guard.check()
            if decision.defer:
                self.logger.info("Reminder prompt deferred: %s", decision.reason)
                self._schedule_prompt_retry()
                return
        self.show_reminder()

    def review_pending(self) -> None:
        if self.database.pending_interval_count() == 0:
            self._notify("Time Capture", "There are no pending intervals to review.")
            return
        self._attempt_show_pending(force=True)

    def show_reminder(self) -> None:
        interval = self.database.oldest_pending_interval()
        if interval is None:
            self._update_ui()
            return
        if self._reminder_dialog is None:
            dialog = ReminderDialog()
            dialog.setWindowIcon(self.icon)
            dialog.save_requested.connect(self._save_activity)
            dialog.save_and_end_day_requested.connect(self._save_and_end_day)
            dialog.skip_requested.connect(self._skip_interval)
            dialog.skip_remaining_requested.connect(self._skip_remaining_intervals)
            dialog.add_project_requested.connect(
                lambda: self.show_add_project(parent=dialog)
            )
            dialog.cancelled.connect(self._cancel_reminder)
            self._reminder_dialog = dialog

        self._prompt_timer.stop()
        self._displayed_interval_id = interval.id
        last_context = self.consolidator.latest_context_with_tasks()
        self._reminder_dialog.prepare(
            interval.start_time,
            interval.end_time,
            self.project_names,
            last_context,
            self.database.pending_interval_count(),
            self.database.note_history_by_project_task(interval.start_time.date()),
            self.project_tasks,
        )
        self._reminder_dialog.show()
        self._reminder_dialog.raise_()
        self._reminder_dialog.activateWindow()
        self.tray.showMessage(
            "Time Capture",
            "What have you been working on?",
            QSystemTrayIcon.MessageIcon.Information,
            5000,
        )
        self.logger.info("Reminder displayed for interval id=%s", interval.id)

    def _build_capture_activities(
        self, interval, selected_projects: list[str],
        notes_by_project: dict[str, str], excluded_minutes: float,
    ) -> list[ActivityInput]:
        split_minutes = allocate_minutes(
            interval.duration_minutes, excluded_minutes, len(selected_projects)
        )
        task_map = (
            self._reminder_dialog.tasks_by_project()
            if self._reminder_dialog is not None else {}
        )
        return [
            ActivityInput(
                start_time=interval.start_time,
                end_time=interval.end_time,
                duration_minutes=split_minutes,
                project=project,
                notes=notes_by_project.get(project, ""),
                task=task_map.get(project, ""),
            )
            for project in selected_projects
        ]

    def _save_activity(
        self, selected_projects: list[str], notes_by_project: dict[str, str],
        excluded_minutes: float = 0.0,
    ) -> None:
        interval = self.database.oldest_pending_interval()
        if (
            interval is None
            or self._displayed_interval_id is None
            or interval.id != self._displayed_interval_id
            or not selected_projects
        ):
            self._close_reminder()
            self._update_ui()
            return
        elapsed_minutes = worked_minutes(interval.duration_minutes, excluded_minutes)
        activities = self._build_capture_activities(
            interval, selected_projects, notes_by_project, excluded_minutes
        )
        self.database.create_activities_for_interval(
            interval.id, activities, excluded_minutes=excluded_minutes
        )
        self.logger.info(
            "Saved fixed interval id=%s for %s (%0.2f total minutes)",
            interval.id,
            ", ".join(selected_projects),
            elapsed_minutes,
        )
        export_ok = True
        if bool(self.config.get("auto_export", True)):
            export_ok = self.export_now(silent=True)
        self._advance_pending_queue()
        if not export_ok:
            self._notify(
                "Activity saved",
                "The database was updated, but the master Excel file may be open.",
            )

    def _save_and_end_day(
        self, selected_projects: list[str], notes_by_project: dict[str, str],
        excluded_minutes: float = 0.0,
    ) -> None:
        interval = self.database.oldest_pending_interval()
        if (
            interval is None
            or self._displayed_interval_id is None
            or interval.id != self._displayed_interval_id
            or not selected_projects
        ):
            self._close_reminder()
            self._update_ui()
            return

        elapsed_minutes = worked_minutes(interval.duration_minutes, excluded_minutes)
        activities = self._build_capture_activities(
            interval, selected_projects, notes_by_project, excluded_minutes
        )
        self.database.create_activities_for_interval(
            interval.id, activities, excluded_minutes=excluded_minutes
        )
        self.logger.info(
            "Saved final interval id=%s for %s (%0.2f total minutes) and ended day",
            interval.id,
            ", ".join(selected_projects),
            elapsed_minutes,
        )

        # The displayed interval is explicitly declared to be the final interval.
        # End the active capture session without creating a new partial block after it.
        self._finish_day(queue_current_partial=False)

    def _skip_interval(self) -> None:
        interval = self.database.oldest_pending_interval()
        if (
            interval is None
            or self._displayed_interval_id is None
            or interval.id != self._displayed_interval_id
        ):
            self._close_reminder()
            self._update_ui()
            return
        self.database.skip_capture_interval(interval.id)
        self.logger.info("Skipped fixed interval id=%s", interval.id)
        self._advance_pending_queue()

    def _skip_remaining_intervals(self) -> None:
        pending = self.database.list_capture_intervals(status="pending")
        if len(pending) <= 1:
            if pending:
                self._skip_interval()
            return

        first = pending[0]
        last = pending[-1]
        count = len(pending)
        if first.start_time.date() == last.end_time.date():
            span = (
                f"{first.start_time.strftime('%a, %b %d').replace(' 0', ' ')} "
                f"from {first.start_time.strftime('%I:%M %p').lstrip('0')} "
                f"to {last.end_time.strftime('%I:%M %p').lstrip('0')}"
            )
        else:
            span = (
                f"{first.start_time.strftime('%a, %b %d').replace(' 0', ' ')} "
                f"at {first.start_time.strftime('%I:%M %p').lstrip('0')} through "
                f"{last.end_time.strftime('%a, %b %d').replace(' 0', ' ')} "
                f"at {last.end_time.strftime('%I:%M %p').lstrip('0')}"
            )

        message = QMessageBox(self._reminder_dialog or self.control_window)
        message.setWindowIcon(self.icon)
        message.setIcon(QMessageBox.Icon.Warning)
        message.setWindowTitle("Skip Remaining Intervals")
        message.setText(f"Skip {count} pending intervals?")
        message.setInformativeText(
            f"This will mark all pending intervals {span} as skipped. "
            "Already logged activity will not be changed."
        )
        skip_button = message.addButton(
            "Skip Remaining", QMessageBox.ButtonRole.AcceptRole
        )
        skip_end_button = message.addButton(
            "Skip && End Day", QMessageBox.ButtonRole.DestructiveRole
        )
        message.addButton(QMessageBox.StandardButton.Cancel)
        message.setDefaultButton(QMessageBox.StandardButton.Cancel)
        message.exec()

        clicked = message.clickedButton()
        if clicked not in (skip_button, skip_end_button):
            return

        if clicked == skip_end_button:
            # Capture any full interval that became due while the confirmation was open,
            # then skip every pending block and discard only the active partial block.
            self._finish_day(queue_current_partial=False, skip_pending=True)
            return

        skipped = self.database.skip_all_pending_intervals()
        self.logger.info("Bulk skipped %s pending intervals", skipped)
        self._advance_pending_queue()

    def _advance_pending_queue(self) -> None:
        self._close_reminder()
        self._displayed_interval_id = None
        self._update_ui()
        if self.database.pending_interval_count():
            QTimer.singleShot(0, lambda: self._attempt_show_pending(force=True))
        else:
            QTimer.singleShot(0, self._attempt_deferred_weekly_export)

    def _cancel_reminder(self) -> None:
        self._close_reminder()
        self._displayed_interval_id = None
        if self.state == "running" and self.database.pending_interval_count():
            self._schedule_prompt_retry()
        self.logger.info("Reminder dismissed; capture clock unchanged")
        self._update_ui()

    def _schedule_prompt_retry(self) -> None:
        snooze = int(self.config.get("cancel_snooze_minutes"))
        self._prompt_timer.start(max(1, snooze) * 60 * 1000)
        self.logger.info("Pending reminder retry scheduled in %s minutes", snooze)

    def show_add_project(self, parent=None) -> None:
        if self._add_project_dialog is not None:
            self._add_project_dialog.raise_()
            self._add_project_dialog.activateWindow()
            return
        dialog = AddProjectDialog(parent or self.control_window)
        dialog.setWindowIcon(self.icon)
        dialog.project_submitted.connect(self._add_project)
        dialog.finished.connect(lambda _: self._clear_add_project_dialog())
        self._add_project_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _add_project(self, name: str) -> None:
        assert self._add_project_dialog is not None
        try:
            saved_name = self.projects.add_project(name)
            self.project_names = self.projects.sync_to_database()
        except PermissionError:
            self._add_project_dialog.show_error(
                "ProjectList.xlsx appears to be open. Close it and try again."
            )
            return
        except Exception as exc:
            self.logger.exception("Unable to add project")
            self._add_project_dialog.show_error(str(exc))
            return

        if self._reminder_dialog is not None and self._reminder_dialog.isVisible():
            self._reminder_dialog.refresh_projects(
                self.project_names, select_name=saved_name
            )
        if self._manual_entry_dialog is not None and self._manual_entry_dialog.isVisible():
            self._manual_entry_dialog.refresh_projects(
                self.project_names, select_name=saved_name
            )
        self._add_project_dialog.accept()
        self._notify("Project added", saved_name)
        self.logger.info("Project added: %s", saved_name)

    def _clear_add_project_dialog(self) -> None:
        self._add_project_dialog = None

    def show_manual_entry(self) -> None:
        if self._manual_entry_dialog is not None and self._manual_entry_dialog.isVisible():
            self._manual_entry_dialog.raise_()
            self._manual_entry_dialog.activateWindow()
            return

        dialog = ManualEntryDialog(
            self.project_names,
            note_history_provider=self.database.note_history_by_project_task,
            project_tasks=self.project_tasks,
            parent=self.control_window,
        )
        dialog.setWindowIcon(self.icon)
        dialog.add_project_requested.connect(
            lambda: self.show_add_project(parent=dialog)
        )
        self._manual_entry_dialog = dialog
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            start_time, end_time = dialog.selected_datetimes()
            projects = dialog.selected_projects()
            notes = dialog.notes_by_project()
            tasks = dialog.tasks_by_project()
            overlaps = self.manual_entries.find_overlaps(start_time, end_time)
            if overlaps and not self._confirm_manual_overlap(overlaps):
                return

            ids = self.manual_entries.create_entry(
                start_time, end_time, projects, notes, tasks
            )
            self.logger.info(
                "Added manual time %s to %s for %s; activity_ids=%s",
                start_time,
                end_time,
                ", ".join(projects),
                ids,
            )
            export_ok = True
            if bool(self.config.get("auto_export", True)):
                export_ok = self.export_now(silent=True)
            self._update_ui()
            hours = (end_time - start_time).total_seconds() / 3600.0
            message = f"Added {hours:.2f} hr across {len(projects)} project"
            if len(projects) != 1:
                message += "s"
            if not export_ok:
                message += ". The database is safe, but the master Excel file may be open."
            self._notify("Manual time added", message)
        except Exception as exc:
            self.logger.exception("Unable to add manual time")
            QMessageBox.critical(self.control_window, "Add Time Failed", str(exc))
        finally:
            self._manual_entry_dialog = None

    def _confirm_manual_overlap(self, overlaps: list[TimeOverlap]) -> bool:
        lines: list[str] = []
        for overlap in overlaps[:8]:
            label = "Logged time" if overlap.kind == "logged" else "Pending interval"
            start = overlap.start_time.strftime("%I:%M %p").lstrip("0")
            end = overlap.end_time.strftime("%I:%M %p").lstrip("0")
            lines.append(f"{label}: {start}–{end}")
        if len(overlaps) > 8:
            lines.append(f"...and {len(overlaps) - 8} more overlap(s)")

        message = QMessageBox(self._manual_entry_dialog or self.control_window)
        message.setWindowIcon(self.icon)
        message.setIcon(QMessageBox.Icon.Warning)
        message.setWindowTitle("Overlapping Time")
        message.setText("This manual entry overlaps existing Time Capture data.")
        message.setInformativeText(
            "\n".join(lines)
            + "\n\nAdding it anyway may double-count time. Continue only if that is intentional."
        )
        add_button = message.addButton("Add Anyway", QMessageBox.ButtonRole.AcceptRole)
        message.addButton(QMessageBox.StandardButton.Cancel)
        message.setDefaultButton(QMessageBox.StandardButton.Cancel)
        message.exec()
        return message.clickedButton() == add_button

    def export_this_week(self) -> None:
        today = datetime.now().astimezone().date()
        monday, _ = self.exporter.workweek_range(today)
        if self._export_week_for_start(monday, silent=False):
            deferred = str(self.config.get("pending_weekly_export_week_start", ""))
            if deferred == monday.isoformat():
                self._clear_deferred_weekly_export()

    def _export_week_for_start(self, monday: date, silent: bool = False) -> bool:
        friday = monday + timedelta(days=4)
        destination = self.exporter.weekly_export_path(monday, friday)
        try:
            path = self.exporter.export(
                monday, friday, destination, include_summary=True
            )
        except PermissionError:
            self.logger.warning("Weekly Excel export is locked: %s", destination)
            if not silent:
                QMessageBox.warning(
                    self.control_window,
                    "Weekly Export Unavailable",
                    f"{destination.name} appears to be open. Close it and export again.",
                )
            return False
        except Exception as exc:
            self.logger.exception("Weekly Excel export failed")
            if not silent:
                QMessageBox.critical(
                    self.control_window, "Weekly Export Failed", str(exc)
                )
            return False
        if not silent:
            self._notify("Weekly export complete", str(path))
            self._open_export_folder_after_manual_export(path)
        self.logger.info(
            "Weekly Excel export completed: %s through %s -> %s",
            monday,
            friday,
            path,
        )
        return True

    def _mark_deferred_weekly_export(self, monday: date) -> None:
        self.config.update(
            {"pending_weekly_export_week_start": monday.isoformat()}
        )
        self.logger.info(
            "Weekly export deferred until pending review is complete: week=%s",
            monday,
        )

    def _clear_deferred_weekly_export(self) -> None:
        if str(self.config.get("pending_weekly_export_week_start", "")):
            self.config.update({"pending_weekly_export_week_start": ""})

    def _attempt_deferred_weekly_export(self) -> None:
        raw_start = str(self.config.get("pending_weekly_export_week_start", "")).strip()
        if not raw_start or self.database.pending_interval_count() != 0:
            return
        try:
            monday = date.fromisoformat(raw_start)
        except ValueError:
            self.logger.warning("Ignoring invalid deferred weekly export date: %s", raw_start)
            self._clear_deferred_weekly_export()
            return
        if self._export_week_for_start(monday, silent=True):
            friday = monday + timedelta(days=4)
            self._clear_deferred_weekly_export()
            self._notify(
                "Weekly export complete",
                f"TimeCapture_Week_{monday.isoformat()}_to_{friday.isoformat()}.xlsx",
            )
        else:
            self._notify(
                "Weekly export pending",
                "The weekly file could not be written. Use Export This Week after closing any open copy.",
            )

    def show_export_dialog(self) -> None:
        dialog = ExportDialog(self.control_window)
        dialog.setWindowIcon(self.icon)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        start_date, end_date = dialog.selected_range()
        destination = self.exporter.filtered_export_path(start_date, end_date)
        try:
            path = self.exporter.export(
                start_date, end_date, destination, include_summary=True
            )
        except PermissionError:
            self.logger.warning("Filtered Excel export is locked: %s", destination)
            QMessageBox.warning(
                self.control_window,
                "Export Unavailable",
                f"{destination.name} appears to be open. Close it and export again.",
            )
            return
        except Exception as exc:
            self.logger.exception("Filtered Excel export failed")
            QMessageBox.critical(self.control_window, "Export Failed", str(exc))
            return
        self._notify("Export complete", str(path))
        self._open_export_folder_after_manual_export(path)
        self.logger.info(
            "Filtered Excel export completed: %s through %s -> %s",
            start_date,
            end_date,
            path,
        )

    def show_weekly_summary(self) -> None:
        today = datetime.now().astimezone().date()
        monday, friday = self.exporter.workweek_range(today)
        entries = self.consolidator.consolidate(monday, friday)
        daily_text = self.consolidator.format_daily_summary(entries)
        detailed_text = self.consolidator.format_detailed_summary(entries)
        dialog = SummaryDialog(
            f"Weekly Summary — {monday.strftime('%b %d')} to {friday.strftime('%b %d, %Y')}",
            daily_text,
            detailed_text,
            self.control_window,
        )
        dialog.setWindowIcon(self.icon)
        dialog.exec()

    def show_settings(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dialog = SettingsDialog(self.config.as_dict(), self.control_window)
        dialog.setWindowIcon(self.icon)
        dialog.settings_submitted.connect(self._save_settings)
        dialog.finished.connect(lambda _: self._clear_settings_dialog())
        self._settings_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _save_settings(self, changes: dict) -> None:
        old_paths = (
            self.config.get("database_location"),
            self.config.get("project_list_location"),
            self.config.get("export_location"),
        )
        try:
            self.config.update(changes)
            set_start_with_windows(
                bool(changes["start_with_windows"]), self.paths.home
            )
            apply_theme(self.app, str(changes["theme"]))
        except Exception as exc:
            self.logger.exception("Unable to save settings")
            QMessageBox.critical(self.control_window, "Settings", str(exc))
            return

        new_paths = (
            changes["database_location"],
            changes["project_list_location"],
            changes["export_location"],
        )
        assert self._settings_dialog is not None
        self._settings_dialog.accept()
        self._update_ui()
        if old_paths != new_paths:
            QMessageBox.information(
                self.control_window,
                "Restart Required",
                "Storage location changes will take effect after Time Capture restarts.",
            )
        elif self.state == "running":
            QMessageBox.information(
                self.control_window,
                "Interval Updated",
                "The new reminder interval will apply after Pause/Resume or the next Start Day.",
            )
        self.logger.info("Settings updated")

    def _clear_settings_dialog(self) -> None:
        self._settings_dialog = None

    def export_now(self, silent: bool = False) -> bool:
        try:
            path = self.exporter.export()
        except PermissionError:
            self.logger.warning("Excel export is locked: %s", self.config.export_path)
            if not silent:
                QMessageBox.warning(
                    self.control_window,
                    "Export Unavailable",
                    "TimeCaptureLog.xlsx appears to be open. Close it and export again.",
                )
            return False
        except Exception as exc:
            self.logger.exception("Excel export failed")
            if not silent:
                QMessageBox.critical(self.control_window, "Export Failed", str(exc))
            return False
        if not silent:
            self._notify("Export complete", str(path))
            self._open_export_folder_after_manual_export(path)
        self.logger.info("Master Excel export completed: %s", path)
        return True

    def show_control_window(self) -> None:
        self.control_window.show()
        self.control_window.raise_()
        self.control_window.activateWindow()

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        }:
            self.show_control_window()

    def _notification_clicked(self) -> None:
        pending = self.database.pending_interval_count()
        if should_open_reminder_on_notification_click(pending):
            if self._reminder_dialog is not None and self._displayed_interval_id is not None:
                self._reminder_dialog.show()
                self._reminder_dialog.raise_()
                self._reminder_dialog.activateWindow()
                self.logger.info("Notification clicked; reminder brought to foreground")
            else:
                self.logger.info("Notification clicked; opening pending reminder")
                self._attempt_show_pending(force=True)
            return

        self.logger.info("Notification clicked with no pending interval; opening control window")
        self.show_control_window()

    def _on_next_due_changed(self, _value) -> None:
        self._update_ui()

    def _update_ui(self) -> None:
        interval = int(self.config.get("reminder_interval_minutes"))
        pending = self.database.pending_interval_count()
        week_daily_hours = self.database.current_workweek_daily_hours()
        week_hours = sum(week_daily_hours.values())
        self.control_window.update_state(
            self.state,
            self.scheduler.next_due,
            interval,
            pending,
            week_hours,
            week_daily_hours,
        )
        self.start_action.setEnabled(self.state == "idle")
        self.pause_action.setEnabled(self.state == "running")
        self.resume_action.setEnabled(self.state == "paused")
        self.review_action.setEnabled(pending > 0)
        state_title = "Active" if self.state == "running" else self.state.title()
        pending_suffix = f" — {pending} pending" if pending else ""
        self.tray.setToolTip(f"Time Capture — {state_title}{pending_suffix}")
        self.state_changed.emit(self.state)

    def _close_reminder(self) -> None:
        if self._reminder_dialog is not None:
            self._reminder_dialog.blockSignals(True)
            self._reminder_dialog.hide()
            self._reminder_dialog.blockSignals(False)

    def _notify(self, title: str, message: str) -> None:
        if self.tray.isVisible():
            self.tray.showMessage(
                title, message, QSystemTrayIcon.MessageIcon.Information, 4000
            )

    def _open_export_folder_after_manual_export(self, exported_path: Path) -> None:
        """Open the exported workbook's folder without affecting export success.

        Manual exports should be easy to find, but a File Explorer error must
        not turn a successfully written Excel workbook into a failed export.
        Automatic/background exports must never call this method.
        """
        try:
            self._open_folder(exported_path.parent)
        except Exception:
            self.logger.exception(
                "Export succeeded, but its folder could not be opened: %s",
                exported_path.parent,
            )

    @staticmethod
    def _open_folder(path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def exit_application(self) -> None:
        self._exiting = True
        if self.state == "running":
            now = datetime.now().astimezone()
            self._capture_due_intervals(now)
            self._queue_partial(self.timeline.stop(now), "application exit")
        self.scheduler.stop()
        self._prompt_timer.stop()
        self.control_window.allow_close = True
        self.control_window.close()
        self.tray.hide()
        self.app.quit()
