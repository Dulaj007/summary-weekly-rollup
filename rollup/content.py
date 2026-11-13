"""Turns an email into tables and lines of text, in the order they are read.

Emails are full of tables that only place things on the page, often inside of each other. Every
table here has only its own rows, and a cell only its own text, so nothing is counted twice.
"""

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import Comment, Declaration, Doctype, ProcessingInstruction

SPACES = re.compile(r"[ \t\r\f\v\u00a0]+")
LINE_ENDS = {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "hr"}
HIDDEN = (Comment, Declaration, Doctype, ProcessingInstruction)


@dataclass
class Content:
    """`blocks` has tables (lists of rows) and lines (strings)."""

    blocks: list = field(default_factory=list)

    @property
    def tables(self) -> list[list[list[str]]]:
        return [block for block in self.blocks if isinstance(block, list)]

    @property
    def text(self) -> str:
        lines = []
        for block in self.blocks:
            lines += [block] if isinstance(block, str) else [" ".join(filter(None, row)) for row in block]
        return "\n".join(lines)


def clean(text: str) -> str:
    """One space between words, no empty lines."""
    lines = (SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def _table_of(node) -> Tag | None:
    return node.find_parent("table")


def _text(node: Tag, table: Tag | None) -> str:
    """The text of a node without the text of tables in it."""
    parts = []
    for child in node.descendants:
        if _table_of(child) is not table:
            continue
        if isinstance(child, Tag):
            if child.name in LINE_ENDS:
                parts.append("\n")
        elif isinstance(child, NavigableString) and not isinstance(child, HIDDEN):
            # Line breaks in the source of a page are only spaces
            parts.append(str(child).replace("\n", " "))
            parent = child.parent
            if parent and parent.name in LINE_ENDS and child is parent.contents[-1]:
                parts.append("\n")
    return clean("".join(parts))


def _span(cell: Tag, name: str) -> int:
    value = str(cell.get(name, "1"))
    return min(max(int(value), 1), 50) if value.isdigit() else 1


def _grid(table: Tag) -> list[list[str]]:
    """The rows of a table. Cells that span several columns leave empty ones, so columns stay in line."""
    rows: list[list[str]] = []
    waiting: dict[int, int] = {}  # column -> rows that are still covered by a cell from above
    for tr in table.find_all("tr"):
        if _table_of(tr) is not table:
            continue
        row: list[str] = []

        def skip_covered(row=row):
            while waiting.get(len(row), 0) > 0:
                waiting[len(row)] -= 1
                row.append("")

        for cell in tr.find_all(["td", "th"]):
            if _table_of(cell) is not table:
                continue
            skip_covered()
            width, height = _span(cell, "colspan"), _span(cell, "rowspan")
            for i in range(width):
                if height > 1:
                    waiting[len(row)] = height - 1
                row.append(_text(cell, table) if i == 0 else "")
        skip_covered()
        if any(row):
            rows.append(row)
    return rows


def read_html(html: str) -> Content:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "head", "title"]):
        tag.decompose()
    content = Content()

    def add_text(text: str):
        content.blocks += clean(text).split("\n") if clean(text) else []

    # Walk through the page: text between tables becomes lines, every table a block
    buffer: list[str] = []

    def walk(node: Tag):
        for child in node.children:
            if isinstance(child, Tag):
                if child.name == "table":
                    add_text("".join(buffer))
                    buffer.clear()
                    add_table(child)
                    continue
                if child.name in LINE_ENDS:
                    buffer.append("\n")
                walk(child)
                if child.name in LINE_ENDS:
                    buffer.append("\n")
            elif not isinstance(child, HIDDEN):
                buffer.append(str(child).replace("\n", " "))

    def add_table(table: Tag):
        rows = _grid(table)
        if rows:
            # A table with one column only places text on the page
            if max(len(row) for row in rows) == 1:
                add_text("\n".join(row[0] for row in rows))
            else:
                content.blocks.append(rows)
        for inner in table.find_all("table"):
            if _table_of(inner) is table:
                add_table(inner)

    walk(soup)
    add_text("".join(buffer))
    return content


def read_content(html: str, text: str) -> Content:
    """The HTML if there is some, otherwise the plain text."""
    content = read_html(html) if html and html.strip() else Content()
    if not content.blocks:
        content.blocks = [line for line in clean(text or "").split("\n") if line]
    return content
