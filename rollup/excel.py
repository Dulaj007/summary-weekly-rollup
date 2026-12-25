"""Writes the weekly report as an Excel file."""

import re
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .collect import Week

INK = "2B2350"
RED = "B3261E"
HEAD = PatternFill("solid", start_color=INK)
WARN = PatternFill("solid", start_color="FBE3DF")
LINE = Side(style="thin", color="D9D4E3")
NOTES = {"missing": "No email", "waiting": "No email yet", "later": "", "free": "", "complete": ""}


def sheet_name(name: str, taken: list[str]) -> str:
    """Excel allows 31 characters and no []:*?/\\ in the names of sheets."""
    base = re.sub(r"[\[\]:*?/\\]+", "-", name).strip("' ") or "Week"
    name, count = base[:31], 2
    while name.casefold() in [other.casefold() for other in taken]:
        end = f" {count}"
        name, count = base[: 31 - len(end)] + end, count + 1
    return name


def _format(value) -> str:
    return "#,##0.##" if isinstance(value, float) else "#,##0"


def _head(sheet: Worksheet, row: int, titles: list[str]) -> None:
    for column, title in enumerate(titles, 1):
        cell = sheet.cell(row, column, title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEAD
        cell.alignment = Alignment(horizontal="left" if column == 1 else "right", vertical="center", wrap_text=True)
    sheet.row_dimensions[row].height = 32


def _title(sheet: Worksheet, text: str, first: date, last: date) -> None:
    sheet["A1"] = text
    sheet["A1"].font = Font(bold=True, size=16, color=INK)
    sheet["A2"] = f"{first:%d %b %Y} to {last:%d %b %Y}"
    sheet["A2"].font = Font(color="6B6480")


def _week_sheet(book: Workbook, week: Week, today: date) -> str:
    sheet = book.create_sheet(sheet_name(week.name, book.sheetnames))
    _title(sheet, week.name, week.days[0].date, week.days[-1].date)
    _head(sheet, 4, ["Date", "Emails", *week.fields, "Note"])
    note = len(week.fields) + 3
    sheet.cell(4, note).alignment = Alignment(horizontal="left", vertical="center")

    for row, day in enumerate(week.days, 5):
        state = day.state(today)
        cell = sheet.cell(row, 1, day.date)
        cell.number_format = "ddd d mmm yyyy"
        cell.alignment = Alignment(horizontal="left")
        sheet.cell(row, 2, len(day.readings))
        for column, name in enumerate(week.fields, 3):
            cell = sheet.cell(row, column, day.values[name])
            cell.number_format = _format(day.values[name])
            if name in day.missing:
                cell.fill = WARN
        text = f"Not found: {', '.join(day.missing)}" if state == "incomplete" else NOTES[state]
        sheet.cell(row, note, text or None).font = Font(color=RED)
        for column in range(1, note + 1):
            sheet.cell(row, column).border = Border(bottom=LINE)
            if state == "missing":
                sheet.cell(row, column).fill = WARN

    end = 4 + len(week.days)
    total = end + 1
    # Numbers and not formulas: Excel shows formulas of downloaded files as 0 until editing is allowed
    for column, value in enumerate(["Total", week.emails, *week.totals.values()], 1):
        sheet.cell(total, column, value).number_format = _format(value)
    for column in range(1, note):
        sheet.cell(total, column).font = Font(bold=True, color=INK, size=12)
        sheet.cell(total, column).border = Border(
            top=Side(style="medium", color=INK), bottom=Side(style="double", color=INK)
        )

    sheet.column_dimensions["A"].width = 19
    sheet.column_dimensions["B"].width = 10
    for column, name in enumerate(week.fields, 3):
        sheet.column_dimensions[get_column_letter(column)].width = min(max(len(name) + 2, 12), 24)
    sheet.column_dimensions[get_column_letter(note)].width = 40
    sheet.freeze_panes = "B5"
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    chart = BarChart()
    chart.title = None
    chart.height, chart.width = 8, 22
    chart.gapWidth = 60
    chart.add_data(Reference(sheet, min_col=3, max_col=note - 1, min_row=4, max_row=end), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=5, max_row=end))
    chart.x_axis.number_format = "ddd"
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.y_axis.majorGridlines = None
    chart.legend.position = "b"
    for series, color in zip(chart.series, [INK, "D98E04", RED, "3F7D6E", "8A7FB8", "7A5C3E"], strict=False):
        series.graphicalProperties.solidFill = color
    sheet.add_chart(chart, f"A{total + 3}")
    return sheet.title


def _overview(sheet: Worksheet, weeks: list[Week], names: list[str], today: date) -> None:
    _title(sheet, "Week", weeks[0].days[0].date, weeks[0].days[-1].date)
    row = 4
    for week, name in zip(weeks, names, strict=True):
        cell = sheet.cell(row, 1, week.name)
        cell.font = Font(bold=True, color=INK, size=12, underline="single")
        cell.hyperlink = f"#'{name.replace(chr(39), chr(39) * 2)}'!A1"
        problems = week.problems(today)
        sheet.cell(row, 3, "; ".join(problems) or None).font = Font(color=RED)
        for field, value in week.totals.items():
            row += 1
            sheet.cell(row, 1, field)
            sheet.cell(row, 2, value).number_format = _format(value)
        row += 2
    sheet.column_dimensions["A"].width = 34
    sheet.column_dimensions["B"].width = 14
    sheet.column_dimensions["C"].width = 70
    sheet.sheet_view.showGridLines = False


def _emails(sheet: Worksheet, weeks: list[Week]) -> None:
    """Every number with the email it comes from, to check a total."""
    _head(sheet, 1, ["Process", "Received", "Subject", "Field", "Number"])
    for column in range(2, 5):
        sheet.cell(1, column).alignment = Alignment(horizontal="left", vertical="center")
    for week in weeks:
        for day in week.days:
            for reading in day.readings:
                for name, value in reading.values.items():
                    # As text, because a subject that starts with "=" would be a formula
                    sheet.append(
                        [week.name, reading.email.received, None, name, "not found" if value is None else value]
                    )
                    subject = sheet.cell(sheet.max_row, 3)
                    subject.value = reading.email.subject
                    subject.data_type = "s"
                    sheet.cell(sheet.max_row, 2).number_format = "ddd d mmm hh:mm"
                    if value is None:
                        sheet.cell(sheet.max_row, 5).font = Font(color=RED)
    for letter, width in zip("ABCDE", (26, 18, 60, 26, 12), strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def build(weeks: list[Week], today: date | None = None) -> Workbook:
    today = today or date.today()
    book = Workbook()
    overview = book.active
    overview.title = "Overview"
    names = [_week_sheet(book, week, today) for week in weeks]
    if len(weeks) > 1:
        _overview(overview, weeks, names, today)
    else:
        book.remove(overview)
    _emails(book.create_sheet(sheet_name("Emails", book.sheetnames)), weeks)
    return book


def write(weeks: list[Week], path: Path) -> Path:
    """Saves the report. If the file is open in Excel, the new one gets a number."""
    path.parent.mkdir(parents=True, exist_ok=True)
    book = build(weeks)
    for count in range(1, 100):
        target = path if count == 1 else path.with_stem(f"{path.stem} ({count})")
        try:
            book.save(target)
            return target
        except PermissionError:
            continue
    raise PermissionError(f"{path} cannot be written.")
