from __future__ import annotations

import logging
import os
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
)

from timecapture import __version__
from timecapture.config import ConfigManager, parse_workday_start
from timecapture.consolidation import ActivityConsolidator
from timecapture.database import DatabaseManager
from timecapture.exporter import ExcelExporter, week_period_label, week_to_auto_export
from timecapture.exclusion import allocate_minutes, worked_minutes
from timecapture.interruption import InterruptionGuard
from timecapture.manual_entry import ManualEntryManager, TimeOverlap
from timecapture.models import ActivityInput
from timecapture.notification_behavior import should_open_reminder_on_notification_click
from timecapture.paths import AppPaths
from timecapture.pending_queue import interval_by_id, next_pending_id, queue_position
from timecapture.projects import ProjectManager
from timecapture.reminder import ReminderScheduler
from timecapture.sleep_detect import (
    HEARTBEAT_SECONDS,
    intervals_inside,
    is_sleep_gap,
    sleep_summary,
)
from timecapture.startup import set_start_with_windows
from timecapture.timeline import FixedIntervalTimeline, TimeInterval, recovery_interval
from timecapture.updater import check_is_due, format_version, latest_tag, notice_for
from timecapture.ui.add_project_dialog import AddProjectDialog
from timecapture.ui.control_window import ControlWindow
from timecapture.ui.entries_dialog import EntriesDialog
from timecapture.ui.export_dialog import ExportDialog
from timecapture.ui.manual_entry_dialog import ManualEntryDialog
from timecapture.ui.reminder_dialog import ReminderDialog
from timecapture.ui.settings_dialog import SettingsDialog
from timecapture.ui.summary_dialog import SummaryDialog
from timecapture.ui.styles import apply_theme, make_app_icon


MIN_PARTIAL_INTERVAL_MINUTES = 0.1
CAPTURE_RETRY_SECONDS = 60
STARTUP_WARNING_DELAY_MS = 5000
# Leave room for the recovery/pending/warning notifications shown at launch.
UPDATE_CHECK_DELAY_MS = 10_000


class TimeCaptureController(QObject):
    state_changed = Signal(str)
    # Emitted from the update-check worker thread with the latest tag name, or
    # None on failure; Qt queues it to the slot on the UI thread.
    update_check_finished = Signal(object)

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
        self._capture_failure_reported = False
        self._displayed_interval_id: int | None = None
        self._reminder_dialog: ReminderDialog | None = None
        self._add_project_dialog: AddProjectDialog | None = None
        self._settings_dialog: SettingsDialog | None = None
        self._manual_entry_dialog: ManualEntryDialog | None = None
        self._entries_dialog: EntriesDialog | None = None
        # Injectable for tests; None makes the real network request.
        self._update_opener = None
        self._notified_update_version: str | None = None
        self.update_check_finished.connect(self._on_update_check_finished)

        self.database = DatabaseManager(config.database_path)
        self.projects = ProjectManager(config.project_list_path, self.database)
        self.projects.ensure_workbook()
        self.projects.ensure_tasks_sheet()
        self.project_names = self.projects.sync_to_database()
        self.project_tasks = self.projects.read_tasks()
        # Non-fatal problems found while loading; shown once from launch().
        self._startup_warnings = [
            warning
            for warning in (config.load_warning, self.projects.read_warning)
            if warning
        ]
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

        # Wall-clock heartbeat: a beat that arrives far too late means the
        # process was suspended (sleep/hibernate) while the clock kept running.
        self._heartbeat = QTimer(self)
        self._heartbeat.setInterval(HEARTBEAT_SECONDS * 1000)
        self._heartbeat.timeout.connect(self._on_heartbeat)
        self._last_heartbeat: datetime | None = None
        self._sleep_prompt_open = False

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
        self.control_window.edit_entries_requested.connect(self.show_entries)
        self.control_window.update_dismissed.connect(self._dismiss_update)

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
        recovery_message = self._recover_interrupted_session()
        pending = self.database.pending_interval_count()
        self.logger.info(
            "Application ready. Database=%s ProjectList=%s Export=%s Pending=%s",
            self.config.database_path,
            self.config.project_list_path,
            self.config.export_path,
            pending,
        )
        if recovery_message is not None:
            self._notify("Time Capture", recovery_message)
        elif pending:
            self._notify(
                "Time Capture",
                f"{pending} interval{'s' if pending != 1 else ''} still need review.",
            )
        if self._startup_warnings:
            for warning in self._startup_warnings:
                self.logger.warning("Startup warning: %s", warning)
            # Let an earlier launch notification stay readable before this one.
            delay = STARTUP_WARNING_DELAY_MS if recovery_message or pending else 0
            QTimer.singleShot(delay, self._show_startup_warnings)
        QTimer.singleShot(0, self._attempt_deferred_weekly_export)
        self._start_heartbeat()
        QTimer.singleShot(UPDATE_CHECK_DELAY_MS, self._begin_update_check)

    def _show_startup_warnings(self) -> None:
        self._notify(
            "Time Capture",
            "\n".join(self._startup_warnings),
            QSystemTrayIcon.MessageIcon.Warning,
        )

    def _recover_interrupted_session(self) -> str | None:
        """Restore at most the one block in progress when the app last stopped uncleanly.

        Returns the notification text, or None when the previous run ended cleanly.
        The app is left paused; nothing is auto-skipped or auto-resumed.
        """
        try:
            state, active_start = self.database.get_session_state()
        except Exception:
            self.logger.exception("Unable to read persisted session state")
            return None
        if state != "running":
            return None

        now = datetime.now().astimezone()
        interval = None
        if active_start is not None:
            interval = recovery_interval(
                active_start, now, int(self.config.get("reminder_interval_minutes"))
            )
        if interval is not None and self.database.has_capture_interval_starting_at(
            interval.start_time
        ):
            # The block was already queued before the process stopped.
            interval = None
        if interval is not None:
            self.database.create_capture_interval(interval.start_time, interval.end_time)
            self.logger.info(
                "Recovered interrupted block %s to %s", interval.start_time, interval.end_time
            )
        else:
            self.logger.info(
                "Previous session was interrupted (block start=%s); nothing to recover",
                active_start,
            )

        self.state = "paused"
        self._persist_session_state()
        self._update_ui()

        if active_start is not None:
            message = (
                "Time Capture was interrupted during the block that began at "
                f"{self._format_clock(active_start, now)}."
            )
        else:
            message = "Time Capture was interrupted while capturing."
        if interval is not None:
            message += (
                f" The block {self._format_span(interval.start_time, interval.end_time)} "
                "was added for review — skip it if you were not working."
            )
        return message + " Press Resume to start capturing again."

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
        self.edit_entries_action = QAction("Edit Entries…", self)
        self.edit_entries_action.triggered.connect(self.show_entries)
        menu.addAction(self.start_action)
        menu.addAction(self.pause_action)
        menu.addAction(self.resume_action)
        menu.addAction(self.review_action)
        menu.addAction(self.edit_entries_action)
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
        self._persist_session_state()
        self._start_heartbeat()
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
        self._persist_session_state()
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
        self._persist_session_state()
        self._start_heartbeat()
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
        queued_partial: TimeInterval | None = None
        if self.state == "running":
            self._capture_due_intervals(ended_at)
            partial = self.timeline.stop(ended_at)
            if queue_current_partial:
                queued_partial = self._queue_partial(partial, "end day")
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
        self._persist_session_state()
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
        if queued_partial is not None:
            minutes = max(1, round(queued_partial.duration_minutes))
            pending_text = (
                f"The last {minutes} minute{'s' if minutes != 1 else ''} "
                f"({self._format_span(queued_partial.start_time, queued_partial.end_time)}) "
                f"were added for review. {pending_text}"
            )

        weekly_text = ""
        # The Saturday-Friday week ends on Friday, which writes the weekly
        # file. Ending a day on Saturday or Sunday (re)writes the week that
        # just finished, so it is exported even if Friday was never ended.
        week_start = week_to_auto_export(ended_at.date())
        if week_start is not None and bool(
            self.config.get("auto_export_weekly_on_friday", True)
        ):
            if pending == 0:
                if self._export_week_for_start(week_start, silent=True):
                    self._clear_deferred_weekly_export()
                    weekly_text = " Weekly export created."
                else:
                    self._mark_deferred_weekly_export(week_start)
                    weekly_text = " Weekly export is pending because the file could not be written."
            else:
                self._mark_deferred_weekly_export(week_start)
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
        created = 0
        save_failed = False
        try:
            created = self._capture_due_intervals(now)
            self._capture_failure_reported = False
        except Exception:
            # The timeline was not advanced, so the same intervals are retried.
            save_failed = True
            self.logger.exception(
                "Could not save due capture intervals; retrying in %s seconds",
                CAPTURE_RETRY_SECONDS,
            )
            if not self._capture_failure_reported:
                self._capture_failure_reported = True
                self._notify(
                    "Time Capture",
                    "Could not save this interval — retrying",
                    QSystemTrayIcon.MessageIcon.Warning,
                )
        finally:
            # Always re-arm the timer so a failure can never silently stop the clock.
            if self.state == "running":
                if save_failed or self.timeline.next_boundary is None:
                    self.scheduler.schedule_at(
                        datetime.now().astimezone()
                        + timedelta(seconds=CAPTURE_RETRY_SECONDS)
                    )
                else:
                    self.scheduler.schedule_at(self.timeline.next_boundary)
        self._update_ui()
        if created or self.database.pending_interval_count():
            self._attempt_show_pending()

    def _capture_due_intervals(self, now: datetime) -> int:
        """Store every interval due at ``now``; the clock advances only after the write succeeds."""
        intervals, new_boundary = self.timeline.preview_due(now)
        if not intervals:
            return 0
        self.database.create_capture_intervals(intervals)
        self.timeline.commit_boundary(new_boundary)
        self._persist_session_state()
        for interval in intervals:
            self.logger.info(
                "Queued scheduled interval %s to %s",
                interval.start_time,
                interval.end_time,
            )
        if self._reminder_dialog is not None and self._reminder_dialog.isVisible():
            self._refresh_reminder_queue()
        return len(intervals)

    def _start_heartbeat(self) -> None:
        """Start the sleep-detection heartbeat unless it is already running.

        The first beat after a (re)start has nothing to compare against, so
        time spent with the heartbeat stopped is never mistaken for sleep.
        """
        if self._heartbeat.isActive():
            return
        self._last_heartbeat = None
        self._heartbeat.start()

    def _on_heartbeat(self) -> None:
        now = datetime.now().astimezone()
        previous = self._last_heartbeat
        # Record the beat before any prompt: the modal runs a nested event
        # loop, and later beats must measure from here, not from before sleep.
        self._last_heartbeat = now
        if previous is None or self._sleep_prompt_open:
            return
        try:
            self._handle_sleep_gap(previous, now)
        except Exception:
            self.logger.exception("Unable to handle the gap after %s", previous)

    def _handle_sleep_gap(
        self,
        start: datetime,
        now: datetime,
        ask: Callable[[], bool] | None = None,
    ) -> int:
        """Offer to skip the pending intervals that fall entirely inside a sleep gap.

        ``ask()`` returns True to skip them (the default shows a modal). Nothing
        is skipped without it. Returns the number of intervals skipped.
        """
        if not is_sleep_gap(start, now):
            return 0
        self.logger.info("Heartbeat gap detected: %s to %s", start, now)
        if self.state != "running":
            return 0
        # Record the boundaries that passed while asleep, as a late reminder would.
        if self._capture_due_intervals(now) and self.timeline.next_boundary is not None:
            self.scheduler.schedule_at(self.timeline.next_boundary)
        # Stored times are whole seconds; compare at the same precision.
        window_start = start.replace(microsecond=0)
        asleep = intervals_inside(
            self.database.list_capture_intervals(status="pending"), window_start, now
        )
        if not asleep:
            self._update_ui()
            return 0

        if ask is None:
            ask = lambda: self._ask_skip_sleep_intervals(start, now, len(asleep))
        self._sleep_prompt_open = True
        try:
            skip = ask()
        finally:
            self._sleep_prompt_open = False
        if not skip:
            self.logger.info(
                "Kept %s interval(s) from the sleep gap for review", len(asleep)
            )
            self._update_ui()
            self._attempt_show_pending()
            return 0

        ids = [interval.id for interval in asleep]
        skipped = self.database.skip_capture_intervals(ids)
        self.logger.info(
            "Skipped %s interval(s) inside the sleep gap %s to %s", skipped, start, now
        )
        if self._displayed_interval_id in ids:
            self._advance_pending_queue()
        else:
            self._update_ui()
            self._attempt_show_pending()
        return skipped

    def _ask_skip_sleep_intervals(
        self, start: datetime, now: datetime, count: int
    ) -> bool:
        message = QMessageBox(self.control_window)
        message.setWindowIcon(self.icon)
        message.setIcon(QMessageBox.Icon.Question)
        message.setWindowTitle("Computer was asleep")
        message.setText(sleep_summary(start, now))
        message.setInformativeText(
            f"{count} interval(s) fall inside that window. "
            "Skip them if you weren't working."
        )
        skip_button = message.addButton("Skip them", QMessageBox.ButtonRole.AcceptRole)
        keep_button = message.addButton("Keep them", QMessageBox.ButtonRole.RejectRole)
        message.setDefaultButton(skip_button)
        message.setEscapeButton(keep_button)
        message.exec()
        return message.clickedButton() == skip_button

    def _queue_partial(
        self, interval: TimeInterval | None, reason: str
    ) -> TimeInterval | None:
        if interval is None or interval.duration_minutes < MIN_PARTIAL_INTERVAL_MINUTES:
            return None
        self.database.create_capture_interval(interval.start_time, interval.end_time)
        self.logger.info(
            "Queued partial interval for %s: %s to %s",
            reason,
            interval.start_time,
            interval.end_time,
        )
        return interval

    def _persist_session_state(self) -> None:
        """Record running/paused/idle and the current block start for crash recovery."""
        active_start = self.timeline.active_start if self.state == "running" else None
        try:
            self.database.set_session_state(self.state, active_start)
        except Exception:
            self.logger.exception("Unable to persist session state=%s", self.state)

    def _attempt_show_pending(self, force: bool = False) -> None:
        pending = self.database.pending_interval_count()
        if pending == 0:
            self._update_ui()
            return
        if self._reminder_dialog is not None and self._reminder_dialog.isVisible():
            self._refresh_reminder_queue()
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
        pending = self.database.list_capture_intervals(status="pending")
        if not pending:
            self._update_ui()
            return
        interval = pending[0]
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
            dialog.navigate_requested.connect(self._navigate_pending)
            dialog.cancelled.connect(self._cancel_reminder)
            self._reminder_dialog = dialog

        self._prompt_timer.stop()
        self._present_interval(interval, pending)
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

    def _present_interval(self, interval, pending=None) -> None:
        """Load ``interval`` into the reminder dialog with its queue position.

        ``pending`` is the oldest-first pending list; it is re-read when omitted.
        The pending count and the position counter both come from this one list.
        """
        if pending is None:
            pending = self.database.list_capture_intervals(status="pending")
        self._displayed_interval_id = interval.id
        self._reminder_dialog.prepare(
            interval.start_time,
            interval.end_time,
            self.project_names,
            self.consolidator.latest_context_with_tasks(),
            len(pending),
            self.database.note_history_by_project_task(interval.start_time.date()),
            self.project_tasks,
            queue_position=queue_position(pending, interval.id),
            interval_id=interval.id,
        )
        self._reminder_dialog.retain_drafts(item.id for item in pending)

    def _refresh_reminder_queue(self, pending=None) -> None:
        """Update the open reminder's pending count and position counter."""
        if self._reminder_dialog is None:
            return
        if pending is None:
            pending = self.database.list_capture_intervals(status="pending")
        self._reminder_dialog.update_pending_count(len(pending))
        self._reminder_dialog.set_queue_position(
            queue_position(pending, self._displayed_interval_id)
        )

    def _navigate_pending(self, direction: int) -> None:
        if self._reminder_dialog is None:
            return
        self._reminder_dialog.save_draft()
        # Re-read: another path may have resolved or reverted intervals meanwhile.
        pending = self.database.list_capture_intervals(status="pending")
        target_id = next_pending_id(pending, self._displayed_interval_id, direction)
        if target_id is None:
            self._advance_pending_queue()
            return
        if target_id == self._displayed_interval_id:
            self._refresh_reminder_queue(pending)
            return
        self._present_interval(interval_by_id(pending, target_id), pending)
        self.logger.info("Reminder moved to pending interval id=%s", target_id)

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
        # Resolve the interval on screen; navigation means it need not be the oldest.
        interval = interval_by_id(
            self.database.list_capture_intervals(status="pending"),
            self._displayed_interval_id,
        )
        if interval is None or not selected_projects:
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
        interval = interval_by_id(
            self.database.list_capture_intervals(status="pending"),
            self._displayed_interval_id,
        )
        if interval is None or not selected_projects:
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

        # Time since the last boundary is still unreviewed work time; queue it as a
        # normal pending interval so the user can log or skip it rather than lose it.
        self._finish_day(queue_current_partial=True)

    def _skip_interval(self) -> None:
        interval = interval_by_id(
            self.database.list_capture_intervals(status="pending"),
            self._displayed_interval_id,
        )
        if interval is None:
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
            last_end_provider=self.database.last_activity_end,
            workday_start=parse_workday_start(self.config.get("workday_start")),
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

    def show_entries(self) -> None:
        if self._entries_dialog is not None and self._entries_dialog.isVisible():
            self._entries_dialog.raise_()
            self._entries_dialog.activateWindow()
            return

        dialog = EntriesDialog(
            self.database,
            self.project_names,
            project_tasks=self.project_tasks,
            note_history_provider=self.database.note_history_by_project_task,
            parent=self.control_window,
        )
        dialog.setWindowIcon(self.icon)
        dialog.entry_changed.connect(self.logger.info)
        self._entries_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._entries_dialog = None
        self._update_ui()
        if not dialog.changed:
            return
        self._refresh_reminder_after_entry_changes()
        if bool(self.config.get("auto_export", True)) and not self.export_now(silent=True):
            self._notify(
                "Entries changed",
                "The database was updated, but the master Excel file may be open.",
            )

    def _refresh_reminder_after_entry_changes(self) -> None:
        if self._reminder_dialog is None or not self._reminder_dialog.isVisible():
            return
        pending = self.database.list_capture_intervals(status="pending")
        if not pending:
            self._advance_pending_queue()
        elif interval_by_id(pending, self._displayed_interval_id) is None:
            # The interval on screen is gone; fall back to the oldest pending.
            self.show_reminder()
        else:
            # Still valid. A delete may have returned an older interval to the
            # queue, which shifts the position; the counter follows it.
            self._refresh_reminder_queue(pending)

    def export_this_week(self) -> None:
        today = datetime.now().astimezone().date()
        saturday, _ = DatabaseManager.week_bounds(today)
        if self._export_week_for_start(saturday, silent=False):
            deferred = str(self.config.get("pending_weekly_export_week_start", ""))
            if deferred == saturday.isoformat():
                self._clear_deferred_weekly_export()

    def _export_week_for_start(self, week_day: date, silent: bool = False) -> bool:
        # week_bounds normalises any date (including a Monday saved by an
        # older version as the deferred week) to its Saturday-Friday week.
        saturday, friday = DatabaseManager.week_bounds(week_day)
        destination = self.exporter.week_export_path(saturday)
        try:
            path = self.exporter.export(
                saturday,
                friday,
                destination,
                include_summary=True,
                period_label=week_period_label(saturday, friday),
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
            saturday,
            friday,
            path,
        )
        return True

    def _mark_deferred_weekly_export(self, saturday: date) -> None:
        self.config.update(
            {"pending_weekly_export_week_start": saturday.isoformat()}
        )
        self.logger.info(
            "Weekly export deferred until pending review is complete: week=%s",
            saturday,
        )

    def _clear_deferred_weekly_export(self) -> None:
        if str(self.config.get("pending_weekly_export_week_start", "")):
            self.config.update({"pending_weekly_export_week_start": ""})

    def _attempt_deferred_weekly_export(self) -> None:
        raw_start = str(self.config.get("pending_weekly_export_week_start", "")).strip()
        if not raw_start or self.database.pending_interval_count() != 0:
            return
        try:
            week_day = date.fromisoformat(raw_start)
        except ValueError:
            self.logger.warning("Ignoring invalid deferred weekly export date: %s", raw_start)
            self._clear_deferred_weekly_export()
            return
        if self._export_week_for_start(week_day, silent=True):
            self._clear_deferred_weekly_export()
            self._notify(
                "Weekly export complete",
                self.exporter.week_export_path(week_day).name,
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
        saturday, friday = DatabaseManager.week_bounds(today)
        entries = self.consolidator.consolidate(saturday, friday)
        daily_text = self.consolidator.format_daily_summary(entries)
        detailed_text = self.consolidator.format_detailed_summary(entries)
        dialog = SummaryDialog(
            f"Weekly Summary — Sat {saturday.strftime('%b %d')} to Fri {friday.strftime('%b %d, %Y')}",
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
        # Update the Windows Run entry before saving, so settings.json never
        # claims Time Capture starts at sign-in when the registry write failed.
        wanted = bool(changes["start_with_windows"])
        previous = bool(self.config.get("start_with_windows"))
        try:
            set_start_with_windows(wanted, self.paths.home)
        except OSError as exc:
            self.logger.exception("Unable to update Start with Windows")
            if wanted != previous:
                self._report_start_with_windows_failure(wanted, previous, exc)
                return
            # The setting did not change, so the existing entry is still in
            # place; do not block unrelated settings over a refresh failure.
        try:
            self.config.update(changes)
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
        if not changes.get("check_for_updates", True):
            self.control_window.set_update_notice(None)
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

    def _report_start_with_windows_failure(
        self, wanted: bool, previous: bool, exc: OSError
    ) -> None:
        action = "turn on" if wanted else "turn off"
        parent = self._settings_dialog or self.control_window
        if self._settings_dialog is not None:
            self._settings_dialog.start_windows.setChecked(previous)
        QMessageBox.warning(
            parent,
            "Start with Windows",
            f"Time Capture could not {action} starting automatically when you sign in.\n\n"
            "Windows did not allow the change to the startup registry entry "
            "(HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run). "
            "This is usually caused by an organization policy or security software.\n\n"
            "Nothing was saved and the checkbox has been reset. Press Save Settings "
            "again to keep your other changes.\n\n"
            f"Details: {exc}",
        )

    def _clear_settings_dialog(self) -> None:
        self._settings_dialog = None

    def _begin_update_check(self) -> None:
        """Check for a newer release at most once a day, off the UI thread.

        Within 24 hours of a successful check the stored result is reused, so
        the notice survives a restart without another network call.
        """
        if not self.config.get("check_for_updates", True):
            return
        last_checked = str(self.config.get("update_last_checked", ""))
        if not check_is_due(last_checked, datetime.now().astimezone()):
            self._show_update_notice(str(self.config.get("update_latest_version", "")))
            return
        threading.Thread(
            target=self._run_update_check,
            args=(self._update_opener,),
            name="TimeCaptureUpdateCheck",
            daemon=True,
        ).start()

    def _run_update_check(self, opener) -> None:
        """Worker thread: the network call only; no widgets or settings here."""
        try:
            latest = latest_tag(opener=opener)
        except Exception:
            self.logger.exception("Update check failed")
            latest = None
        try:
            self.update_check_finished.emit(latest)
        except Exception:
            # The controller can already be gone if the app quit mid-check.
            self.logger.exception("Unable to deliver the update check result")

    def _on_update_check_finished(self, latest: str | None) -> None:
        if not latest:
            # Leave update_last_checked unchanged so the next launch retries.
            return
        latest = format_version(latest)
        try:
            self.config.update(
                {
                    "update_last_checked": datetime.now()
                    .astimezone()
                    .isoformat(timespec="seconds"),
                    "update_latest_version": latest,
                }
            )
        except Exception:
            self.logger.exception("Unable to record the update check")
        self._show_update_notice(latest)

    def _show_update_notice(self, latest: str) -> None:
        notice = notice_for(
            __version__, latest, str(self.config.get("update_dismissed_version", ""))
        )
        if notice is None:
            self.control_window.set_update_notice(None)
            return
        self.logger.info("Update available: %s (running %s)", notice.latest, __version__)
        self.control_window.set_update_notice(notice.latest)
        if self._notified_update_version != notice.latest:
            self._notified_update_version = notice.latest
            self._notify(
                f"Update available: {notice.latest}",
                f"Double-click {notice.command} in your Time Capture folder",
            )

    def _dismiss_update(self, version: str) -> None:
        self.control_window.set_update_notice(None)
        try:
            self.config.update({"update_dismissed_version": version})
        except Exception:
            self.logger.exception("Unable to save the dismissed update version")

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
        week_daily_hours = self.database.current_week_daily_hours()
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

    def _notify(
        self,
        title: str,
        message: str,
        icon: QSystemTrayIcon.MessageIcon = QSystemTrayIcon.MessageIcon.Information,
    ) -> None:
        if self.tray.isVisible():
            self.tray.showMessage(title, message, icon, 4000)

    @staticmethod
    def _format_clock(value: datetime, reference: datetime) -> str:
        clock = value.strftime("%I:%M %p").lstrip("0")
        if value.date() == reference.date():
            return clock
        return f"{value.strftime('%a, %b %d').replace(' 0', ' ')} {clock}"

    def _format_span(self, start: datetime, end: datetime) -> str:
        now = datetime.now().astimezone()
        start_text = self._format_clock(start, now)
        end_text = self._format_clock(end, start)
        return f"{start_text}–{end_text}"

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

    def shutdown(self, reason: str = "application exit") -> None:
        """Queue the in-progress block like Pause does and clear the running state.

        Safe to call more than once: after the first call the timeline has no
        active start, so later calls (e.g. aboutToQuit after tray Exit) queue nothing.
        If the write fails, the persisted state stays 'running' so the next launch
        recovers the block instead.
        """
        if self.state == "running" and self.timeline.active_start is not None:
            now = datetime.now().astimezone()
            try:
                self._capture_due_intervals(now)
                # Write the partial before stopping the clock so a failed write
                # leaves the timeline intact (and still recoverable on next launch).
                start = self.timeline.active_start
                partial = TimeInterval(start, now) if now > start else None
                self._queue_partial(partial, reason)
            except Exception:
                self.logger.exception(
                    "Unable to queue the in-progress block during %s", reason
                )
                return
            self.timeline.pause(now)
            self.state = "paused"
            self._persist_session_state()
            self.logger.info("Capture stopped for %s", reason)
        self.scheduler.stop()
        self._prompt_timer.stop()
        self._heartbeat.stop()

    def handle_about_to_quit(self) -> None:
        self.shutdown("application quit")

    def handle_commit_data_request(self, _manager) -> None:
        # Windows logoff/shutdown. The session end can still be cancelled by
        # another application, so leave the UI in an honest paused state.
        self.shutdown("session end")
        try:
            self._update_ui()
        except Exception:
            self.logger.exception("Unable to refresh UI after session end request")

    def exit_application(self) -> None:
        self._exiting = True
        self.shutdown("application exit")
        self.scheduler.stop()
        self._prompt_timer.stop()
        self._heartbeat.stop()
        self.control_window.allow_close = True
        self.control_window.close()
        self.tray.hide()
        self.app.quit()
