from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from timecapture.database import DatabaseManager


class ProjectManager:
    """Keeps ProjectList.xlsx authoritative and mirrors it into SQLite."""

    def __init__(self, workbook_path: Path, database: DatabaseManager) -> None:
        self.workbook_path = workbook_path
        self.database = database

    def ensure_workbook(self) -> None:
        if self.workbook_path.exists():
            return
        self.workbook_path.parent.mkdir(parents=True, exist_ok=True)
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Projects"
        sheet["A1"] = "Project"
        sheet["A1"].font = Font(bold=True, color="FFFFFF")
        sheet["A1"].fill = PatternFill("solid", fgColor="2F5D8C")
        sheet.freeze_panes = "A2"
        sheet.column_dimensions["A"].width = 42
        workbook.save(self.workbook_path)

    def read_projects(self) -> list[str]:
        self.ensure_workbook()
        workbook = load_workbook(self.workbook_path, read_only=True, data_only=True)
        try:
            sheet = workbook.active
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

    def sync_to_database(self) -> list[str]:
        projects = self.read_projects()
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
            sheet = workbook.active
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
