"""Finds numbers in text. Dates, times and codes like "Q4" are not numbers."""

import re

NUMBER = re.compile(
    r"""
    (?<![\w.,/#-])(?<!\d:)          # not inside of a word, date, code or time
    (?P<negative>\((?=[\d.,\s]+\)))?  # (12) is how accountants write -12
    [+\-\u2212]?
    (?:\d{1,3}(?:[,\u00a0\u202f]\d{3})+|\d+)
    (?:\.\d+)?
    (?(negative)\))
    (?![\w/#]|[.,:\-]\d|,\d)        # the same on the other side
    """,
    re.VERBOSE,
)


def to_number(text: str) -> int | float:
    digits = re.sub(r"[^\d.\-]", "", text.replace("\u2212", "-"))
    value = float(digits)
    if text.startswith("("):
        value = -abs(value)
    return int(value) if value.is_integer() else value


def find_numbers(text: str) -> list[tuple[int, int, int | float]]:
    """All numbers in a text as (start, end, value)."""
    return [(m.start(), m.end(), to_number(m.group())) for m in NUMBER.finditer(text)]


def first_number(text: str) -> int | float | None:
    match = NUMBER.search(text)
    return to_number(match.group()) if match else None
