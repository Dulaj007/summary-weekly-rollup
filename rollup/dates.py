"""Weeks go from Monday to Sunday."""

import re
from datetime import date, timedelta


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def parse_day(text: str) -> date:
    """2026-11-10, or a week like 2026-W46."""
    week = re.fullmatch(r"(\d{4})-?W(\d{1,2})", text.strip(), re.IGNORECASE)
    if week:
        return date.fromisocalendar(int(week[1]), int(week[2]), 1)
    return date.fromisoformat(text.strip())


def week_of(day: date) -> tuple[date, date]:
    """The first and the last day of the week."""
    start = monday(day)
    return start, start + timedelta(days=6)


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]
