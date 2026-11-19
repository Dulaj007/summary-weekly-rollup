"""The command line."""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

from . import config, excel
from .collect import Week, collect
from .dates import parse_day, week_of
from .demo import PROCESSES, Demo
from .sources import Folder, Outlook, SourceError


def _day(text: str) -> date:
    try:
        return parse_day(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f'"{text}" is not a date like 2026-11-10 or a week like 2026-W46') from error


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Adds up the numbers of daily summary emails. Without options it opens the page in your browser.",
    )
    what = parser.add_argument_group("write a report")
    what.add_argument("--process", nargs="+", metavar="KEY", help="one or more processes from the configuration")
    what.add_argument("--all", action="store_true", help="all processes, in one file")
    what.add_argument("--output", type=Path, metavar="FILE", help="where to save it (default: in the folder reports)")
    when = parser.add_argument_group("which days (default: this week)")
    when.add_argument("--last-week", action="store_true", help="the week before this one")
    when.add_argument("--date", type=_day, help="the week with this day, 2026-11-10 or 2026-W46")
    when.add_argument("--start", type=_day, help="the first day")
    when.add_argument("--end", type=_day, help="the day after the last day (default: 7 days after --start)")
    where = parser.add_argument_group("where the emails are")
    where.add_argument("--source", metavar="FOLDER", help="a folder with saved .eml files instead of Outlook")
    where.add_argument("--demo", action="store_true", help="invented emails, to try everything")
    where.add_argument("--config", type=Path, default=config.DEFAULT, metavar="FILE", help="other configuration file")
    page = parser.add_argument_group("the page")
    page.add_argument("--port", type=int, default=8021)
    page.add_argument("--no-browser", action="store_true", help="only start it, do not open the browser")
    return parser


def pick_days(args, today: date) -> tuple[date, date]:
    """The first and the last day of the report."""
    if args.end and not args.start:
        raise config.ConfigError("--end needs --start.")
    if args.start:
        last = args.end - timedelta(days=1) if args.end else args.start + timedelta(days=6)
        if last < args.start:
            raise config.ConfigError("--end has to be after --start.")
        return args.start, last
    return week_of(args.date or (today - timedelta(days=7) if args.last_week else today))


def show(week: Week, today: date) -> str:
    """The week as text for the terminal."""
    titles = ["", "Emails", *week.fields]
    rows = [titles]
    for day in week.days:
        values = [day.values[name] for name in week.fields]
        rows.append(
            [f"{day.date:%a %d %b}", str(len(day.readings) or "-"), *("-" if v is None else f"{v:,}" for v in values)]
        )
    rows.append(["Total", str(week.emails), *(f"{week.totals[name]:,}" for name in week.fields)])
    widths = [max(len(row[i]) for row in rows) for i in range(len(titles))]
    lines = [
        "  ".join(
            cell.ljust(w) if not i else cell.rjust(w) for i, (cell, w) in enumerate(zip(row, widths, strict=True))
        )
        for row in rows
    ]
    rule = "-" * len(lines[0])
    text = [week.name, lines[0], rule, *lines[1:-1], rule, lines[-1]]
    return "\n".join(text + [f"! {problem}" for problem in week.problems(today)])


def run(args) -> int:
    processes = PROCESSES if args.demo else config.load(args.config)

    def open_source():
        return Demo() if args.demo else Folder(args.source) if args.source else Outlook()

    if not args.process and not args.all:
        if args.output or args.date or args.start or args.end or args.last_week:
            raise config.ConfigError("Say which report you want: --all, or --process with a name.")
        from .server import serve

        return serve(open_source, processes, None if args.demo else args.config, args.port, not args.no_browser)

    if not processes:
        raise config.ConfigError("There are no processes yet. Start `python main.py` and choose an email.")
    chosen = list(processes) if args.all else args.process
    unknown = [key for key in chosen if key not in processes]
    if unknown:
        raise config.ConfigError(f"Unknown process {', '.join(unknown)}. There are: {', '.join(processes)}.")

    today = date.today()
    first, last = pick_days(args, today)
    weeks = collect(open_source(), {key: processes[key] for key in chosen}, first, last)
    print("\n\n".join(show(week, today) for week in weeks))
    if not any(week.emails for week in weeks):
        print(f"\nNo emails found from {first} to {last}, so there is no report.")
        return 1
    name = chosen[0] if len(chosen) == 1 else "week"
    path = excel.write(weeks, args.output or config.ROOT / "reports" / f"{name}_{first}_to_{last}.xlsx")
    print(f"\nReport: {path.resolve()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    # Old terminals on Windows cannot show every letter
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        return run(args)
    except (config.ConfigError, SourceError, PermissionError) as error:
        print(error, file=sys.stderr)
        return 2
