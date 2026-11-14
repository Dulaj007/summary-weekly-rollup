"""Reads the configured fields from an email.

A field works in one of two ways, chosen with "mode" in the configuration:

"label" (default)   The number that belongs to a label, like "Total: 42", in text or in a table.
"table_column"      A column of a table with one row per item. Takes the row with the total
                    ("total_row"), or adds up all other rows ("sum_rows").

A number that is not found is None and never 0, so that the report can show what is missing.
"""

import re
from collections.abc import Iterator

from .content import Content
from .numbers import NUMBER, find_numbers, first_number, to_number

Number = int | float
SEPARATOR = re.compile(r"\s*[:=\u2013\u2014]\s*|\s+-\s+|\s*-(?=\d)|\s+")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" \t\n:=.-\u2013\u2014*").casefold()


def _name_pattern(name: str) -> re.Pattern:
    """Matches whole words, with or without the s of the plural: "Total" is not in "Subtotal"."""
    words = r"\s+".join(re.escape(word) for word in name.strip().split())
    return re.compile(rf"(?<!\w){words}(?:s|es)?(?!\w)", re.IGNORECASE)


def _is_name(text: str, name: str) -> bool:
    return bool(_name_pattern(name).fullmatch(text.strip(" \t\n:=.-\u2013\u2014*")))


# ---- Labels


def _after(text: str, end: int) -> Number | None:
    """The number right after a label: "Total: 42", "Total - 42", "Total (all queues): 42"."""
    rest = text[end:]
    separator = SEPARATOR.match(rest)
    if separator:
        rest = rest[separator.end() :]
    colon = re.match(r"[^:\d]*\([^)]*\)\s*[:=]?\s*|[^:=\d]*[:=]\s*", rest)
    if colon:
        rest = rest[colon.end() :]
    match = NUMBER.search(rest)
    return to_number(match.group()) if match else None


def _in_lines(text: str, name: str) -> list[tuple[bool, Number]]:
    """Numbers of a label in lines of text, as (label stands alone, number)."""
    lines = text.split("\n")
    found = []
    for i, line in enumerate(lines):
        for match in _name_pattern(name).finditer(line):
            exact = not re.search(r"\w", line[: match.start()]) and bool(
                re.match(r"\s*(?:[:=\u2013\u2014-]|\(?[+\-\u2212]?\d|$)", line[match.end() :])
            )
            number = _after(line, match.end())
            if number is None and exact and not re.search(r"\w", line[match.end() :]) and i + 1 < len(lines):
                # The number is below the label, if that line has nothing else in it
                numbers = find_numbers(lines[i + 1])
                if len(numbers) == 1 and not re.search(r"[^\W\d]", lines[i + 1]):
                    number = numbers[0][2]
            if number is not None:
                found.append((exact, number))
                break
    return found


def _in_table(rows: list[list[str]], name: str) -> list[tuple[bool, Number]]:
    found = []
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if not _name_pattern(name).search(cell):
                continue
            words = re.sub(r"\([^)]*\)", "", cell)  # "Total (2 queues)" is the label "Total"
            exact = _is_name(words, name)
            inside = _in_lines(cell, name)
            if inside:
                found += inside
                continue
            if find_numbers(words) and not exact:
                continue
            # The next number in the row, up to the next label
            number = None
            for other in row[c + 1 :]:
                number = first_number(other)
                if number is not None or re.search(r"[^\W\d]{2}", other):
                    break
            # Labels on top and one row with numbers below
            if number is None and len(rows) == r + 2 and c < len(rows[r + 1]) and not any(find_numbers(x) for x in row):
                number = first_number(rows[r + 1][c])
            if number is not None:
                found.append((exact, number))
    return found


def _read_label(content: Content, field: dict) -> Number | None:
    found = []
    for block in content.blocks if content.tables else []:
        if isinstance(block, list):
            found += _in_table(block, field["label"])
    lines: list[str] = []
    for block in [*content.blocks, []]:
        if isinstance(block, str):
            lines.append(block)
        elif lines:
            found += _in_lines("\n".join(lines), field["label"])
            lines = []
    # "Total: 42" is better than "Total time: 300"
    best = [number for exact, number in found if exact] or [number for _, number in found]
    if not best:
        return None
    how = field.get("occurrence", "first")
    return sum(best) if how == "sum" else best[-1] if how == "last" else best[0]


# ---- Columns of tables


def _find_column(rows: list[list[str]], header: str) -> tuple[int, int] | None:
    """The row and the column of a header. There can be a title above the headers."""
    top = rows[: min(4, len(rows) - 1)]
    for matches in (
        lambda cell: _norm(cell) == _norm(header),
        lambda cell: _is_name(cell, header),
        lambda cell: bool(_name_pattern(header).search(cell)),
        lambda cell: _norm(header) in _norm(cell),
    ):
        for r, row in enumerate(top):
            for c, cell in enumerate(row):
                if cell and len([x for x in row if x]) > 1 and matches(cell):
                    return r, c
    return None


def _adds_up(rows: list[list[str]]) -> bool:
    """True if the last row is the sum of the others in at least one column."""
    for column in range(1, len(rows[-1])):
        numbers = [first_number(row[column]) if column < len(row) else None for row in rows]
        if len(rows) > 2 and numbers[-1] and numbers[-1] == sum(n or 0 for n in numbers[:-1]):
            return True
    return False


def _split_total(rows: list[list[str]], keyword: str) -> tuple[list[list[str]], list[str] | None]:
    """Separates the row with the total. "Total Care Clinic" is a clinic, "Grand Total" is not."""
    name = re.compile(rf"(?:(?:grand|overall|sum|week|day|all)\s+)?{re.escape(keyword.strip())}s?", re.IGNORECASE)
    first = [next((cell for cell in row if cell), "") for row in rows]
    total = [i for i, cell in enumerate(first) if name.fullmatch(_norm(cell))]
    if not total and rows and _name_pattern(keyword).search(first[-1]) and _adds_up(rows):
        total = [len(rows) - 1]
    return [row for i, row in enumerate(rows) if i not in total], rows[total[-1]] if total else None


def _read_column(content: Content, field: dict) -> Number | None:
    for rows in content.tables:
        place = _find_column(rows, field["column_header"])
        if not place:
            continue
        top, column = place
        items, total = _split_total(rows[top + 1 :], field.get("total_row_keyword") or "total")
        if field.get("aggregate", "sum_rows") == "total_row":
            number = first_number(total[column]) if total and column < len(total) else None
            if number is not None:
                return number
            continue
        numbers = [first_number(row[column]) for row in items if column < len(row)]
        numbers = [number for number in numbers if number is not None]
        if numbers:
            return sum(numbers)
    return None


def read_field(content: Content, field: dict) -> Number | None:
    return _read_column(content, field) if field.get("mode") == "table_column" else _read_label(content, field)


def read_fields(content: Content, fields: list[dict]) -> dict[str, Number | None]:
    return {field["name"]: read_field(content, field) for field in fields}


# ---- The other way round: from a number in an email to a field

Place = tuple[int, int, int, int]  # Block, row, column, and where the number starts in the text


def places(content: Content) -> Iterator[tuple[Place, int, Number]]:
    """All numbers of an email: their place, where they end, and the value."""
    for b, block in enumerate(content.blocks):
        for r, row in enumerate([[block]] if isinstance(block, str) else block):
            for c, cell in enumerate(row):
                for start, end, value in find_numbers(cell):
                    yield (b, r, c, start), end, value


def used_places(content: Content, fields: list[dict]) -> dict[Place, str]:
    """Which numbers the fields come from: change one number after the other and see what happens."""
    before = read_fields(content, fields)
    used = {}
    for (b, r, c, start), end, value in list(places(content)):
        blocks = list(content.blocks)
        text = blocks[b] if isinstance(blocks[b], str) else blocks[b][r][c]
        changed = f"{text[:start]}{abs(value) + 1_000_003}{text[end:]}"
        if isinstance(blocks[b], str):
            blocks[b] = changed
        else:
            blocks[b] = [list(row) for row in blocks[b]]
            blocks[b][r][c] = changed
        after = read_fields(Content(blocks), fields)
        names = [name for name in before if after[name] != before[name]]
        if names:
            used[b, r, c, start] = ", ".join(names)
    return used


def _label_before(text: str) -> str:
    """The words right before a number: "Finished. Total claims: " -> "Total claims"."""
    text = re.split(r"[.;|\n]\s*(?=\S)|\d", text.rstrip(" \t:=-\u2013\u2014(\n"))[-1]
    return text.strip(" \t:=-\u2013\u2014,()")


def suggest_field(content: Content, block: int, row: int, column: int, start: int) -> dict | None:
    """The field that reads the number at this place, or None if there is no reliable way."""
    source = content.blocks[block]
    cell = source if isinstance(source, str) else source[row][column]
    number = next((value for begin, _, value in find_numbers(cell) if begin == start), None)
    if number is None:
        return None
    options: list[dict] = []

    def add_label(label: str):
        if re.search(r"[^\W\d]", label):
            options.extend({"name": label, "label": label, "occurrence": how} for how in ("first", "last"))

    before = _label_before(cell[:start])
    add_label(before)
    if isinstance(source, str):
        if not before and block and isinstance(content.blocks[block - 1], str):
            add_label(content.blocks[block - 1].strip(" :"))
    else:
        cells = source[row]
        has_letters = [bool(re.search(r"[^\W\d]", text)) for text in cells]
        if len(source) > 2 and len(cells) > 2:
            for top in range(min(4, row)):
                header = source[top][column] if column < len(source[top]) else ""
                if re.search(r"[^\W\d]", header) and not find_numbers(header):
                    name = re.sub(r"\s+", " ", header).strip()
                    base = {"name": name, "mode": "table_column", "column_header": name}
                    first = next((text for text in cells if text), "")
                    if re.search(r"\btotals?\b", first, re.IGNORECASE):
                        options.append({**base, "aggregate": "total_row", "total_row_keyword": "total"})
                    break
        for c in range(column - 1, -1, -1):
            if has_letters[c]:
                add_label(re.sub(r"\s+", " ", cells[c]).strip(" :"))
                break
        if row and len(source) == 2 and column < len(source[0]):
            add_label(re.sub(r"\s+", " ", source[0][column]).strip(" :"))

    # Only offer what really finds this number
    return next((field for field in options if read_field(content, field) == number), None)
