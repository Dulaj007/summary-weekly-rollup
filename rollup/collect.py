"""Adds up the emails of a process, day by day."""

import re
from dataclasses import dataclass, field
from datetime import date

from .config import WEEKDAYS
from .content import Content, read_content
from .dates import days_between
from .extract import Number, read_fields
from .sources import Email, Source

WORK_DAYS = WEEKDAYS[:5]


@dataclass
class Reading:
    """What was found in one email. A number that was not found is None."""

    email: Email
    values: dict[str, Number | None]


@dataclass
class Day:
    date: date
    expected: bool
    readings: list[Reading] = field(default_factory=list)
    values: dict[str, Number | None] = field(default_factory=dict)

    @property
    def missing(self) -> list[str]:
        """Fields that were not found in at least one email of this day."""
        return [name for name in self.values if any(reading.values[name] is None for reading in self.readings)]

    def state(self, today: date) -> str:
        if self.readings:
            return "incomplete" if self.missing else "complete"
        if self.date > today:
            return "later"
        if not self.expected:
            return "free"
        return "waiting" if self.date == today else "missing"


@dataclass
class Week:
    key: str
    name: str
    fields: list[str]
    days: list[Day]

    @property
    def totals(self) -> dict[str, Number]:
        return {name: tidy(sum(day.values.get(name) or 0 for day in self.days)) for name in self.fields}

    @property
    def emails(self) -> int:
        return sum(len(day.readings) for day in self.days)

    def problems(self, today: date) -> list[str]:
        """Everything a person should look at before trusting the totals."""
        found = []
        for day in self.days:
            state = day.state(today)
            if state == "missing":
                found.append(f"{day.date:%a} {day.date}: no email")
            if state == "incomplete":
                found.append(f"{day.date:%a} {day.date}: {', '.join(day.missing)} not found in the email")
        return found


def tidy(number: Number) -> Number:
    """0.1 + 0.2 is 0.3, and 42.0 is 42."""
    number = round(number, 6)
    return int(number) if float(number).is_integer() else number


def _fold(text: str) -> str:
    return re.sub(r"\s+", " ", text).casefold()


def belongs(mail: Email, content: Content, process: dict) -> bool:
    """All conditions of the process have to fit. Upper and lower case do not matter."""
    checks = [
        ("subject_contains", mail.subject),
        ("sender_contains", mail.sender),
        ("match_text", f"{mail.text}\n{content.text}"),
    ]
    return all(_fold(process[name]).strip() in _fold(text) for name, text in checks if process.get(name))


def add_up(day: Day, fields: list[str], repeat: str) -> None:
    """Several emails on one day are added up, or only the last one counts."""
    if repeat == "last":
        day.readings = day.readings[-1:]
    for name in fields:
        numbers = [reading.values[name] for reading in day.readings if reading.values[name] is not None]
        day.values[name] = tidy(sum(numbers)) if numbers else None


def collect(source: Source, processes: dict[str, dict], first: date, last: date) -> list[Week]:
    weeks = []
    folders: dict[str, list[tuple[Email, Content]]] = {}
    for key, process in processes.items():
        folder = process.get("folder") or "Inbox"
        if folder not in folders:
            folders[folder] = [
                (mail, read_content(mail.html, mail.text)) for mail in source.between(folder, first, last)
            ]
        expected = process.get("days", WORK_DAYS)
        days = {day: Day(day, WEEKDAYS[day.weekday()] in expected) for day in days_between(first, last)}
        for mail, content in folders[folder]:
            if belongs(mail, content, process):
                days[mail.received.date()].readings.append(Reading(mail, read_fields(content, process["fields"])))
        fields = [field["name"] for field in process["fields"]]
        for day in days.values():
            add_up(day, fields, process.get("repeat", "sum"))
        weeks.append(Week(key, process.get("display_name") or key, fields, list(days.values())))
    return weeks
