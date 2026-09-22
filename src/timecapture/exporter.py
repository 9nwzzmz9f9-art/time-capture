from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from timecapture.consolidation import ActivityConsolidator, ConsolidatedEntry
from timecapture.database import DatabaseManager


HEADER_FILL = PatternFill("solid", fgColor="2F5D8C")
ALTERNATE_FILL = PatternFill("solid", fgColor="EAF0F6")


class ExcelExporter:
    """Export raw activity data and optional deterministic summaries."""

    def __init__(self, database: DatabaseManager, export_path: Path) -> None:
        self.database = database
        self.export_path = export_path
        self.consolidator = ActivityConsolidator(database)

    def export(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        destination: Path | None = None,
        include_summary: bool = False,
    ) -> Path:
        if start_date is not None and end_date is not None and start_date > end_date:
            raise ValueError("Export start date cannot be after the end date.")
        activities = self.database.list_activities(start_date, end_date)
        output_path = destination or self.export_path
        output_path.parent.mkdir(parents=True, exist_ok=True)

        workbook = Workbook()
        raw_sheet = workbook.active
        raw_sheet.title = "Time Capture Log"
        headers = ["Date", "Start", "End", "Project", "Hours", "Notes"]
        raw_sheet.append(headers)

        for activity in activities:
            raw_sheet.append(
                [
                    activity.start_time.date(),
                    activity.start_time.time().replace(tzinfo=None),
                    activity.end_time.time().replace(tzinfo=None),
                    activity.project,
                    round(activity.duration_minutes / 60.0, 4),
                    activity.notes,
                ]
            )

        self._format_raw_sheet(raw_sheet)

        if include_summary:
            entries = self.consolidator.consolidate(start_date, end_date)
            self._write_daily_summary(workbook, entries)
            self._write_detailed_summary(workbook, entries)

        with NamedTemporaryFile(
            suffix=".xlsx", delete=False, dir=output_path.parent
        ) as handle:
            temporary_path = Path(handle.name)
        try:
            workbook.save(temporary_path)
            temporary_path.replace(output_path)
        finally:
            workbook.close()
            temporary_path.unlink(missing_ok=True)
        return output_path

    @staticmethod
    def _style_header(sheet, row: int = 1) -> None:
        for cell in sheet[row]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = HEADER_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center")

    @classmethod
    def _format_raw_sheet(cls, sheet) -> None:
        cls._style_header(sheet)
        last_row = max(1, sheet.max_row)
        sheet.auto_filter.ref = f"A1:F{last_row}"
        sheet.freeze_panes = "A2"

        widths = {"A": 13, "B": 11, "C": 11, "D": 34, "E": 11, "F": 60}
        for column, width in widths.items():
            sheet.column_dimensions[column].width = width

        for row_number in range(2, sheet.max_row + 1):
            if row_number % 2 == 0:
                for cell in sheet[row_number]:
                    cell.fill = ALTERNATE_FILL

        for cell in sheet["A"][1:]:
            cell.number_format = "mm/dd/yyyy"
        for column in ("B", "C"):
            for cell in sheet[column][1:]:
                cell.number_format = "h:mm AM/PM"
        for cell in sheet["E"][1:]:
            cell.number_format = "0.00"
        for row in sheet.iter_rows(min_row=2, min_col=6, max_col=6):
            row[0].alignment = Alignment(wrap_text=True, vertical="top")

    @classmethod
    def _write_daily_summary(
        cls, workbook: Workbook, entries: list[ConsolidatedEntry]
    ) -> None:
        sheet = workbook.create_sheet("Daily Summary")
        sheet.append(["Date", "Day", "Project", "Project Hours", "Note", "Note Hours"])
        cls._style_header(sheet)
        sheet.freeze_panes = "A2"

        by_date_project: dict[tuple[date, str], list[ConsolidatedEntry]] = defaultdict(list)
        for entry in entries:
            by_date_project[(entry.activity_date, entry.project)].append(entry)

        for activity_date, project in sorted(
            by_date_project,
            key=lambda key: (key[0], key[1].casefold()),
        ):
            project_entries = sorted(
                by_date_project[(activity_date, project)],
                key=lambda item: item.note.casefold(),
            )
            project_hours = sum(item.duration_minutes for item in project_entries) / 60.0
            for entry in project_entries:
                sheet.append(
                    [
                        activity_date,
                        activity_date.strftime("%A"),
                        project,
                        round(project_hours, 4),
                        entry.note if entry.note else "(No note)",
                        round(entry.hours, 4),
                    ]
                )

        for cell in sheet["A"][1:]:
            cell.number_format = "mm/dd/yyyy"
        for column in ("D", "F"):
            for cell in sheet[column][1:]:
                cell.number_format = "0.00"
        sheet.column_dimensions["A"].width = 13
        sheet.column_dimensions["B"].width = 12
        sheet.column_dimensions["C"].width = 34
        sheet.column_dimensions["D"].width = 15
        sheet.column_dimensions["E"].width = 60
        sheet.column_dimensions["F"].width = 13
        sheet.auto_filter.ref = f"A1:F{max(1, sheet.max_row)}"
        for row_number in range(2, sheet.max_row + 1):
            if row_number % 2 == 0:
                for cell in sheet[row_number]:
                    cell.fill = ALTERNATE_FILL
            sheet.cell(row_number, 5).alignment = Alignment(wrap_text=True, vertical="top")

    @classmethod
    def _write_detailed_summary(
        cls, workbook: Workbook, entries: list[ConsolidatedEntry]
    ) -> None:
        sheet = workbook.create_sheet("Detailed Summary")
        sheet.append(["Date", "Day", "Project", "Note", "Hours", "Time Ranges"])
        cls._style_header(sheet)
        sheet.freeze_panes = "A2"

        for entry in entries:
            ranges = "\n".join(
                f"{item.start_time.strftime('%I:%M %p').lstrip('0')}–"
                f"{item.end_time.strftime('%I:%M %p').lstrip('0')}"
                for item in entry.ranges
            )
            sheet.append(
                [
                    entry.activity_date,
                    entry.activity_date.strftime("%A"),
                    entry.project,
                    entry.note if entry.note else "(No note)",
                    round(entry.hours, 4),
                    ranges,
                ]
            )

        for cell in sheet["A"][1:]:
            cell.number_format = "mm/dd/yyyy"
        for cell in sheet["E"][1:]:
            cell.number_format = "0.00"
        sheet.column_dimensions["A"].width = 13
        sheet.column_dimensions["B"].width = 12
        sheet.column_dimensions["C"].width = 34
        sheet.column_dimensions["D"].width = 60
        sheet.column_dimensions["E"].width = 11
        sheet.column_dimensions["F"].width = 34
        sheet.auto_filter.ref = f"A1:F{max(1, sheet.max_row)}"
        for row_number in range(2, sheet.max_row + 1):
            if row_number % 2 == 0:
                for cell in sheet[row_number]:
                    cell.fill = ALTERNATE_FILL
            sheet.cell(row_number, 4).alignment = Alignment(wrap_text=True, vertical="top")
            sheet.cell(row_number, 6).alignment = Alignment(wrap_text=True, vertical="top")

    @staticmethod
    def workweek_range(reference_date: date | None = None) -> tuple[date, date]:
        """Return the Monday-through-Friday range containing reference_date."""
        reference = reference_date or date.today()
        monday = reference - timedelta(days=reference.weekday())
        friday = monday + timedelta(days=4)
        return monday, friday

    def weekly_export_path(self, start_date: date, end_date: date) -> Path:
        """Return the predictable filename used for weekly automation exports."""
        if end_date < start_date:
            raise ValueError("Weekly export end date cannot be before the start date.")
        filename = (
            f"TimeCapture_Week_{start_date.isoformat()}_to_{end_date.isoformat()}.xlsx"
        )
        return self.export_path.parent / filename

    def export_workweek(self, reference_date: date | None = None) -> Path:
        """Export Monday through Friday with raw and consolidated summary sheets."""
        start_date, end_date = self.workweek_range(reference_date)
        destination = self.weekly_export_path(start_date, end_date)
        return self.export(start_date, end_date, destination, include_summary=True)

    def filtered_export_path(
        self, start_date: date | None, end_date: date | None
    ) -> Path:
        if start_date is None and end_date is None:
            filename = "TimeCapture_All_History.xlsx"
        elif start_date == end_date and start_date is not None:
            filename = f"TimeCapture_{start_date.isoformat()}.xlsx"
        elif start_date is not None and end_date is not None:
            filename = (
                f"TimeCapture_{start_date.isoformat()}_to_{end_date.isoformat()}.xlsx"
            )
        else:
            raise ValueError("Both dates are required for a bounded export.")
        return self.export_path.parent / filename
