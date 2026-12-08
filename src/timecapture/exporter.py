from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from timecapture.consolidation import (
    ActivityConsolidator, ConsolidatedEntry, range_exclusion_label,
)
from timecapture.database import DatabaseManager


HEADER_FILL = PatternFill("solid", fgColor="2F5D8C")
ALTERNATE_FILL = PatternFill("solid", fgColor="EAF0F6")
DAY_FILL = PatternFill("solid", fgColor="D9E6F2")
SUBTOTAL_FILL = PatternFill("solid", fgColor="EEF3F8")
TASK_TOTAL_FILL = PatternFill("solid", fgColor="F5F8FB")
DETAIL_BORDER = Border(bottom=Side(style="thin", color="D9E1EA"))


def week_period_label(saturday: date, friday: date) -> str:
    """Summary line stating that a weekly export covers Saturday through Friday."""
    return (
        f"Week of Sat {saturday.strftime('%b')} {saturday.day}, {saturday.year} – "
        f"Fri {friday.strftime('%b')} {friday.day}, {friday.year} "
        "(Saturday–Friday)"
    )


def week_to_auto_export(ended_on: date) -> date | None:
    """Saturday start of the week the automatic weekly export should cover.

    The Saturday-Friday week ends on Friday, so ending the day on Friday
    exports that week. Ending the day on Saturday or Sunday catches up on the
    week that just finished, for anyone who did not end the day on Friday.
    Monday through Thursday return None.
    """
    weekday = ended_on.weekday()
    if weekday == 4:
        last_friday = ended_on
    elif weekday in (5, 6):
        last_friday = ended_on - timedelta(days=weekday - 4)
    else:
        return None
    saturday, _ = DatabaseManager.week_bounds(last_friday)
    return saturday


class ExcelExporter:
    """Export raw activity data and deterministic consolidated summaries."""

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
        period_label: str | None = None,
    ) -> Path:
        if start_date is not None and end_date is not None and start_date > end_date:
            raise ValueError("Export start date cannot be after the end date.")

        activities = self.database.list_activities(start_date, end_date)
        output_path = destination or self.export_path
        output_path.parent.mkdir(parents=True, exist_ok=True)

        workbook = Workbook()
        if include_summary:
            summary_sheet = workbook.active
            summary_sheet.title = "Consolidated Summary"
            entries = self.consolidator.consolidate(start_date, end_date)
            self._write_consolidated_summary(summary_sheet, entries, period_label)
            raw_sheet = workbook.create_sheet("Raw Data")
        else:
            raw_sheet = workbook.active
            raw_sheet.title = "Raw Data"

        headers = [
            "Date",
            "Start",
            "End",
            "Project",
            "Task",
            "Hours",
            "Notes",
            "Source",
            "Interval Excluded (min)",
        ]
        raw_sheet.append(headers)
        for activity in activities:
            raw_sheet.append(
                [
                    activity.start_time.date(),
                    activity.start_time.time().replace(tzinfo=None),
                    activity.end_time.time().replace(tzinfo=None),
                    activity.project,
                    activity.task,
                    round(activity.duration_minutes / 60.0, 4),
                    activity.notes,
                    activity.source,
                    activity.interval_excluded_minutes,
                ]
            )
        self._format_raw_sheet(raw_sheet)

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
        sheet.auto_filter.ref = f"A1:I{last_row}"
        sheet.freeze_panes = "A2"

        widths = {
            "A": 13,
            "B": 11,
            "C": 11,
            "D": 34,
            "E": 30,
            "F": 11,
            "G": 60,
            "H": 13,
            "I": 22,
        }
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
        for cell in sheet["F"][1:]:
            cell.number_format = "0.00"
        for cell in sheet["I"][1:]:
            cell.number_format = "0.##"
        for row in sheet.iter_rows(min_row=2, min_col=7, max_col=7):
            row[0].alignment = Alignment(wrap_text=True, vertical="top")

    @classmethod
    def _write_consolidated_summary(
        cls, sheet, entries: list[ConsolidatedEntry], period_label: str | None = None
    ) -> None:
        """Write the human-readable Day -> Project -> Task -> Note summary."""
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "A5"

        # Optimized for quickly scanning Project -> Task -> Hours, then
        # referencing the descriptive note and underlying time ranges.
        sheet.column_dimensions["A"].width = 34
        sheet.column_dimensions["B"].width = 30
        sheet.column_dimensions["C"].width = 11
        sheet.column_dimensions["D"].width = 62
        sheet.column_dimensions["E"].width = 44

        sheet.merge_cells("A1:E1")
        title = sheet["A1"]
        title.value = "Consolidated Summary"
        title.font = Font(bold=True, size=16)
        title.alignment = Alignment(vertical="center")
        sheet.row_dimensions[1].height = 24

        total_hours = sum(entry.duration_minutes for entry in entries) / 60.0
        sheet["A2"] = "Total Hours"
        sheet["A2"].font = Font(bold=True)
        sheet["C2"] = round(total_hours, 4)
        sheet["C2"].font = Font(bold=True)
        sheet["C2"].number_format = "0.00"
        sheet["C2"].alignment = Alignment(horizontal="right")

        if period_label:
            # Row 3 is otherwise blank; it states the exact range covered.
            sheet.merge_cells("A3:E3")
            sheet["A3"] = period_label
            sheet["A3"].font = Font(italic=True)

        if not entries:
            sheet["A4"] = "No logged activity for this period."
            return

        by_date: dict[date, list[ConsolidatedEntry]] = defaultdict(list)
        for entry in entries:
            by_date[entry.activity_date].append(entry)

        row = 4
        for activity_date in sorted(by_date):
            day_entries = by_date[activity_date]
            day_hours = sum(item.duration_minutes for item in day_entries) / 60.0

            sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
            day_cell = sheet.cell(row, 1)
            day_cell.value = (
                f"{activity_date.strftime('%A, %b %d').replace(' 0', ' ')}"
                f" — {day_hours:.2f} hr"
            )
            day_cell.font = Font(bold=True, size=12)
            day_cell.fill = DAY_FILL
            day_cell.alignment = Alignment(vertical="center")
            for column in range(1, 6):
                sheet.cell(row, column).fill = DAY_FILL
            sheet.row_dimensions[row].height = 22
            row += 1

            headers = ["Project", "Task", "Hours", "Note", "Time Ranges"]
            for column, value in enumerate(headers, start=1):
                cell = sheet.cell(row, column, value)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = HEADER_FILL
                cell.alignment = Alignment(horizontal="center", vertical="center")
            row += 1

            by_project: dict[str, list[ConsolidatedEntry]] = defaultdict(list)
            for entry in day_entries:
                by_project[entry.project].append(entry)

            for project in sorted(by_project, key=str.casefold):
                project_entries = by_project[project]
                project_hours = (
                    sum(item.duration_minutes for item in project_entries) / 60.0
                )

                # Project header doubles as the daily project subtotal.
                project_row = row
                sheet.cell(row, 1, project)
                sheet.cell(row, 3, round(project_hours, 4))
                sheet.cell(row, 3).number_format = "0.00"
                sheet.cell(row, 3).alignment = Alignment(horizontal="right")
                for column in range(1, 6):
                    cell = sheet.cell(row, column)
                    cell.fill = SUBTOTAL_FILL
                    cell.font = Font(bold=True)
                    cell.border = DETAIL_BORDER
                    cell.alignment = Alignment(vertical="center", wrap_text=True)
                row += 1

                by_task: dict[str, list[ConsolidatedEntry]] = defaultdict(list)
                for entry in project_entries:
                    by_task[entry.task].append(entry)

                task_keys = sorted(
                    by_task,
                    key=lambda value: (value == "", value.casefold()),
                )
                has_named_tasks = any(task for task in task_keys)
                detail_index = 0

                for task in task_keys:
                    task_entries = sorted(
                        by_task[task],
                        key=lambda item: (
                            item.ranges[0].start_time if item.ranges else None,
                            item.note.casefold(),
                        ),
                    )
                    task_hours = (
                        sum(item.duration_minutes for item in task_entries) / 60.0
                    )

                    # Named tasks get their own subtotal/header row so the left
                    # side can be scanned as Project -> Task -> Total Hours.
                    # Taskless historical rows remain simple and are listed
                    # directly beneath the project header.
                    if task:
                        sheet.cell(row, 2, task)
                        sheet.cell(row, 3, round(task_hours, 4))
                        sheet.cell(row, 3).number_format = "0.00"
                        sheet.cell(row, 3).alignment = Alignment(horizontal="right")
                        for column in range(2, 6):
                            cell = sheet.cell(row, column)
                            cell.fill = TASK_TOTAL_FILL
                            cell.border = DETAIL_BORDER
                            if column in (2, 3):
                                cell.font = Font(bold=True)
                            cell.alignment = Alignment(vertical="center", wrap_text=True)
                        row += 1
                    elif has_named_tasks:
                        # Make taskless legacy/current activity explicit when it
                        # appears alongside named tasks for the same project.
                        sheet.cell(row, 2, "(No task)")
                        sheet.cell(row, 3, round(task_hours, 4))
                        sheet.cell(row, 3).number_format = "0.00"
                        sheet.cell(row, 3).alignment = Alignment(horizontal="right")
                        for column in range(2, 6):
                            cell = sheet.cell(row, column)
                            cell.fill = TASK_TOTAL_FILL
                            cell.border = DETAIL_BORDER
                            if column in (2, 3):
                                cell.font = Font(bold=True)
                            cell.alignment = Alignment(vertical="center", wrap_text=True)
                        row += 1

                    for entry in task_entries:
                        ranges = ", ".join(
                            f"{item.start_time.strftime('%I:%M %p').lstrip('0')}–"
                            f"{item.end_time.strftime('%I:%M %p').lstrip('0')}"
                            f"{range_exclusion_label(item)}"
                            for item in entry.ranges
                        )
                        # Project and task are intentionally blank on detail rows;
                        # their hierarchy is carried by the header rows above.
                        sheet.cell(row, 3, round(entry.hours, 4))
                        sheet.cell(row, 3).number_format = "0.00"
                        sheet.cell(row, 3).alignment = Alignment(
                            horizontal="right", vertical="top"
                        )
                        sheet.cell(row, 4, entry.note if entry.note else "(No note)")
                        sheet.cell(row, 5, ranges)
                        for column in range(1, 6):
                            cell = sheet.cell(row, column)
                            cell.border = DETAIL_BORDER
                            cell.alignment = Alignment(
                                wrap_text=column in (4, 5),
                                vertical="top",
                                horizontal="right" if column == 3 else None,
                            )
                            if detail_index % 2 == 1:
                                cell.fill = ALTERNATE_FILL
                        detail_index += 1
                        row += 1

                # Light spacer after each project block.
                row += 1

            # Additional whitespace between days.
            row += 1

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

    def week_export_path(self, saturday: date) -> Path:
        """Weekly file for the Saturday-Friday week containing saturday.

        The filename states the real range: TimeCapture_Week_<sat>_to_<fri>.xlsx.
        """
        saturday, friday = DatabaseManager.week_bounds(saturday)
        return self.weekly_export_path(saturday, friday)

    def export_week(self, reference_date: date | None = None) -> Path:
        """Export Saturday through Friday with consolidated summary and raw data."""
        saturday, friday = DatabaseManager.week_bounds(reference_date or date.today())
        return self.export(
            saturday,
            friday,
            self.week_export_path(saturday),
            include_summary=True,
            period_label=week_period_label(saturday, friday),
        )

    def export_workweek(self, reference_date: date | None = None) -> Path:
        """Compatibility alias for export_week; the weekly file covers Saturday-Friday."""
        return self.export_week(reference_date)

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
