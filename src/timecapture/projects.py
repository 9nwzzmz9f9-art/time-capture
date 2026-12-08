from __future__ import annotations

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from timecapture.database import DatabaseManager
from timecapture.logging_setup import LOGGER_NAME


logger = logging.getLogger(LOGGER_NAME)

PROJECT_LIST_FALLBACK_WARNING = (
    "Project list could not be read — using the projects stored in the database"
)
PROJECTS_SHEET = "Projects"
TASKS_SHEET = "Tasks"
HEADER_FILL = "2F5D8C"


class ProjectManager:
    """Keeps ProjectList.xlsx authoritative and mirrors projects into SQLite.

    Project-specific task choices live in an optional second worksheet named
    ``Tasks`` with columns ``Project`` and ``Task``. If that worksheet is not
    present, Time Capture behaves exactly as it did before task support.
    """

    def __init__(self, workbook_path: Path, database: DatabaseManager) -> None:
        self.workbook_path = workbook_path
        self.database = database
        # Set by read_projects when the workbook could not be read and the
        # projects mirrored in SQLite were used instead.
        self.read_warning: str | None = None

    def ensure_workbook(self) -> None:
        if self.workbook_path.exists():
            return
        self.workbook_path.parent.mkdir(parents=True, exist_ok=True)
        workbook = Workbook()
        projects = workbook.active
        projects.title = PROJECTS_SHEET
        projects["A1"] = "Project"
        projects["A1"].font = Font(bold=True, color="FFFFFF")
        projects["A1"].fill = PatternFill("solid", fgColor=HEADER_FILL)
        projects.freeze_panes = "A2"
        projects.column_dimensions["A"].width = 42

        tasks = workbook.create_sheet(TASKS_SHEET)
        tasks["A1"] = "Project"
        tasks["B1"] = "Task"
        for cell in tasks[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
        tasks.freeze_panes = "A2"
        tasks.column_dimensions["A"].width = 36
        tasks.column_dimensions["B"].width = 36
        workbook.save(self.workbook_path)


    def ensure_tasks_sheet(self) -> bool:
        """Best-effort creation of the optional Tasks worksheet for existing files.

        Returns True when the sheet exists or was created. If the workbook is
        temporarily locked (for example, open in Excel), Time Capture can still
        start and simply behaves as though no tasks are configured.
        """
        self.ensure_workbook()
        try:
            workbook = load_workbook(self.workbook_path)
            try:
                if self._sheet_by_name(workbook, TASKS_SHEET) is not None:
                    return True
                tasks = workbook.create_sheet(TASKS_SHEET)
                tasks["A1"] = "Project"
                tasks["B1"] = "Task"
                for cell in tasks[1]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
                tasks.freeze_panes = "A2"
                tasks.column_dimensions["A"].width = 36
                tasks.column_dimensions["B"].width = 36
                self._atomic_save(workbook)
                return True
            finally:
                workbook.close()
        except Exception:
            # Locked (OSError) or unreadable (e.g. BadZipFile): leave the file alone.
            logger.warning(
                "Could not add a Tasks sheet to %s", self.workbook_path, exc_info=True
            )
            return False

    def read_projects(self) -> list[str]:
        """Return the workbook's projects, or the SQLite mirror if it is unreadable.

        A 0-byte, truncated or sync-conflicted workbook must not stop startup.
        On failure ``read_warning`` is set and the workbook is left untouched.
        """
        self.ensure_workbook()
        try:
            projects = self._read_workbook_projects()
        except Exception:
            logger.exception(
                "Project list %s could not be read; using projects stored in the database",
                self.workbook_path,
            )
            self.read_warning = PROJECT_LIST_FALLBACK_WARNING
            return sorted(self.database.list_projects(active_only=False), key=str.casefold)
        self.read_warning = None
        return projects

    def _read_workbook_projects(self) -> list[str]:
        workbook = load_workbook(self.workbook_path, read_only=True, data_only=True)
        try:
            sheet = self._projects_sheet(workbook)
            projects: list[str] = []
            seen: set[str] = set()
            for row in sheet.iter_rows(min_row=2, max_col=1, values_only=True):
                value = row[0]
                if value is None:
                    continue
                name = str(value).strip()
                normalized = name.casefold()
                if name and normalized not in seen:
                    projects.append(name)
                    seen.add(normalized)
            return sorted(projects, key=str.casefold)
        finally:
            workbook.close()

    def read_tasks(self) -> dict[str, list[str]]:
        """Return project-specific task choices from the optional Tasks sheet.

        Task order follows the workbook row order. Duplicate Project/Task pairs
        are removed case-insensitively. Rows with a blank project or task are
        ignored. A workbook without a Tasks sheet simply returns an empty map.
        """
        self.ensure_workbook()
        try:
            return self._read_workbook_tasks()
        except Exception:
            logger.exception(
                "Tasks could not be read from %s; continuing without tasks",
                self.workbook_path,
            )
            return {}

    def _read_workbook_tasks(self) -> dict[str, list[str]]:
        workbook = load_workbook(self.workbook_path, read_only=True, data_only=True)
        try:
            sheet = self._sheet_by_name(workbook, TASKS_SHEET)
            if sheet is None:
                return {}

            tasks: dict[str, list[str]] = {}
            canonical_projects: dict[str, str] = {}
            seen: dict[str, set[str]] = {}
            for row in sheet.iter_rows(min_row=2, max_col=2, values_only=True):
                project_value, task_value = row
                if project_value is None or task_value is None:
                    continue
                project = " ".join(str(project_value).split())
                task = " ".join(str(task_value).split())
                if not project or not task:
                    continue
                project_key = project.casefold()
                task_key = task.casefold()
                canonical = canonical_projects.setdefault(project_key, project)
                project_seen = seen.setdefault(project_key, set())
                if task_key in project_seen:
                    continue
                project_seen.add(task_key)
                tasks.setdefault(canonical, []).append(task)
            return tasks
        finally:
            workbook.close()

    def sync_to_database(self) -> list[str]:
        projects = self.read_projects()
        if self.read_warning is None:
            # Never rewrite the mirror from the mirror's own fallback copy.
            self.database.synchronize_projects(projects)
        return projects

    def add_project(self, name: str) -> str:
        clean_name = " ".join(name.split())
        if not clean_name:
            raise ValueError("Project name cannot be blank.")
        existing = self.read_projects()
        for project in existing:
            if project.casefold() == clean_name.casefold():
                self.database.upsert_project(project, active=True)
                return project

        workbook = load_workbook(self.workbook_path)
        try:
            sheet = self._projects_sheet(workbook)
            sheet.append([clean_name])
            sheet.column_dimensions["A"].width = max(
                42, min(80, max(len(clean_name) + 4, 20))
            )
            for table in sheet.tables.values():
                table.ref = f"A1:A{sheet.max_row}"
            self._atomic_save(workbook)
        finally:
            workbook.close()
        self.database.upsert_project(clean_name, active=True)
        return clean_name

    @staticmethod
    def _sheet_by_name(workbook, target: str):
        target_key = target.casefold()
        for name in workbook.sheetnames:
            if name.casefold() == target_key:
                return workbook[name]
        return None

    @classmethod
    def _projects_sheet(cls, workbook):
        return cls._sheet_by_name(workbook, PROJECTS_SHEET) or workbook.active

    def _atomic_save(self, workbook: Workbook) -> None:
        self.workbook_path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            suffix=".xlsx", delete=False, dir=self.workbook_path.parent
        ) as handle:
            temporary_path = Path(handle.name)
        try:
            workbook.save(temporary_path)
            temporary_path.replace(self.workbook_path)
        finally:
            temporary_path.unlink(missing_ok=True)
