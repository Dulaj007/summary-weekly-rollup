"""Every case here is a real way in which summary emails are written."""

import pytest

from rollup.content import read_content
from rollup.extract import places, read_field, suggest_field, used_places
from rollup.numbers import find_numbers, first_number


def label(text, **more):
    return {"name": "x", "label": text, **more}


def column(header, aggregate="sum_rows", **more):
    return {"name": "x", "mode": "table_column", "column_header": header, "aggregate": aggregate, **more}


def table(*rows):
    return (
        "<table>" + "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows) + "</table>"
    )


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("42", 42),
        ("1,234", 1234),
        ("1\u00a0234.5", 1234.5),
        ("(12)", -12),
        ("-7", -7),
        ("98.5%", 98.5),
        ("$1,000", 1000),
        ("Total:42", 42),
        ("Q4", None),
        ("11/10/2026", None),
        ("2026-11-10", None),
        ("09:30", None),
        ("v1.2.3", None),
        ("#4711", None),
        ("nothing", None),
    ],
)
def test_numbers(text, number):
    assert first_number(text) == number


def test_all_numbers_of_a_line():
    assert [value for *_, value in find_numbers("42 of 50 on 2026-11-10 at 09:30")] == [42, 50]


CLINICS = table(["Clinic", "Total time", "Total"], ["North", 300, 9], ["Total Care", 200, 7])
WITH_TOTAL = table(["Clinic", "Total", "Failed"], ["North", 9, 1], ["Total Care", 7, 2], ["Grand Total:", 16, 3])


@pytest.mark.parametrize(
    ("html", "text", "field", "number"),
    [
        # Labels
        (table(["Subtotal", 40], ["Total", 42]), "", label("Total"), 42),
        (table(["Total failed", 3], ["Total", 42]), "", label("Total"), 42),
        (table(["Q4 Total: 10"]), "", label("Total"), 10),
        (table(["Total<br>42<br>17 warnings"]), "", label("Total"), 42),
        (table(["Total (2 queues)", "42"]), "", label("Total"), 42),
        (table(["Total", "Failed"], [42, 3]), "", label("Failed"), 3),
        (table(["Total", "", "42"]), "", label("Total"), 42),
        (table(["Total", "n/a", "Failed", "3"]), "", label("Total"), None),
        ("<p>Business Exceptions: <b>4</b></p>", "", label("Business Exception"), 4),
        ("<div>Total</div><div>1,042</div>", "", label("Total"), 1042),
        ("", "Total:\nBusiness Exception: 4", label("Total"), None),
        ("", "Total - 42", label("Total"), 42),
        ("", "Done at 09:30. Total claims: 42", label("Total claims"), 42),
        ("", "Total: 1\nTotal: 2", label("Total", occurrence="last"), 2),
        ("", "Total: 1\nTotal: 2", label("Total", occurrence="sum"), 3),
        ("", "Nothing to do today", label("Total"), None),
        # Tables that only place things on the page
        (f"<table><tr><td>Report 11/10/2026 {table(['Total', 42])}</td></tr></table>", "", label("Total"), 42),
        (
            f"<table><tr><td>{table(['Total', 2], ['Total', 3])}</td></tr></table>",
            "",
            label("Total", occurrence="sum"),
            5,
        ),
        # Columns
        (CLINICS, "", column("Total"), 16),
        (WITH_TOTAL, "", column("Total"), 16),
        (WITH_TOTAL, "", column("Failed", "total_row"), 3),
        (CLINICS, "", column("Total", "total_row"), None),
        (table(["Clinic", "Total"], ["North", 9], ["South", 7], ["Total of all clinics", 16]), "", column("Total"), 16),
        (
            "<table><tr><td colspan=2>Results</td></tr><tr><th>Clinic</th><th>Total</th></tr><tr><td>North</td><td>9</td></tr></table>",
            "",
            column("Total"),
            9,
        ),
        (
            "<table><tr><th>A</th><th>B</th><th>Done</th></tr><tr><td rowspan=2>x</td><td>1</td><td>5</td></tr><tr><td>2</td><td>6</td></tr></table>",
            "",
            column("Done"),
            11,
        ),
    ],
)
def test_read(html, text, field, number):
    assert read_field(read_content(html, text), field) == number


def test_suggest_reads_the_same_number():
    html = f"<p>Finished at 09:30. Total claims: 42</p>{WITH_TOTAL}<div>Skipped</div><div>5</div>"
    content = read_content(html, "")
    fields = {value: suggest_field(content, *place) for place, _, value in places(content)}
    assert fields[42]["label"] == "Total claims"
    assert fields[16]["column_header"] == "Total" and fields[16]["aggregate"] == "total_row"
    assert fields[5]["label"] == "Skipped"
    for value, field in fields.items():
        assert field is None or read_field(content, field) == value


def test_which_numbers_were_used():
    content = read_content(f"<p>Total claims: 16 and 3 more</p>{WITH_TOTAL}", "")
    fields = [label("Total claims"), {**column("Failed", "total_row"), "name": "a"}, {**column("Total"), "name": "b"}]
    assert used_places(content, fields) == {(0, 0, 0, 14): "x", (1, 1, 1, 0): "b", (1, 2, 1, 0): "b", (1, 3, 2, 0): "a"}
