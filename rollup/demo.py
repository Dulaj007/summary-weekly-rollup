"""Invented emails of three robots, to try everything without Outlook."""

import random
from datetime import date, datetime, time, timedelta

from .dates import monday
from .sources import Email, SourceError

PROCESSES = {
    "claim_scrub": {
        "display_name": "Claim Scrub",
        "folder": "Inbox",
        "subject_contains": "Claim Scrub finished",
        "fields": [
            {"name": name, "mode": "table_column", "column_header": header, "aggregate": "total_row"}
            for name, header in [
                ("Total", "Total"),
                ("Success", "Success"),
                ("Business Exceptions", "Bus Exception"),
                ("System Exceptions", "Sys Exception"),
            ]
        ],
    },
    "invoice_matcher": {
        "display_name": "Invoice Matcher",
        "folder": "Inbox",
        "match_text": "Invoice Matcher completed",
        "fields": [
            {"name": "Invoices", "label": "Invoices read"},
            {"name": "Matched", "label": "Matched"},
            {"name": "Exceptions", "label": "Business Exceptions"},
        ],
    },
}
CLINICS = ["Harbour Road", "Lakeside", "Old Town", "North Gate", "Riverbank", "Total Care", "Hill Street"]
STYLE = "font-family:Calibri,sans-serif;font-size:14px;border-collapse:collapse"


def _table(rows: list[list], head=True) -> str:
    cells = [
        "<tr>"
        + "".join(f"<{'th' if head and not i else 'td'}>{cell}</{'th' if head and not i else 'td'}>" for cell in row)
        for i, row in enumerate(rows)
    ]
    return f'<table border="1" cellpadding="5" style="{STYLE}">{"</tr>".join(cells)}</tr></table>'


def _claim_scrub(day: date, rng: random.Random) -> tuple[str, str]:
    rows = []
    for clinic in CLINICS:
        total = rng.randint(18, 74)
        business, system = rng.choices([0, 1, 2, 4], [5, 4, 2, 1])[0], rng.choices([0, 1, 3], [9, 2, 1])[0]
        rows.append([clinic, total, total - business - system, business, system])
    sums = [sum(row[i] for row in rows) for i in range(1, 5)]
    table = _table([["Clinic", "Total", "Success", "Bus Exception", "Sys Exception"], *rows, ["Grand Total", *sums]])
    body = (
        f"<p>Hello team,</p><p>the run of {day:%m/%d/%Y} is done. Started 05:30, finished 06:{rng.randint(10, 59)}.</p>"
    )
    return f"Claim Scrub finished {day:%d %b %Y}", f"{body}{table}<p>This is an automatic message.</p>"


def _invoice_matcher(day: date, rng: random.Random) -> tuple[str, str]:
    read, wrong = rng.randint(210, 460), rng.randint(3, 21)
    # On one day of the week the robot writes no number of matches
    matched = "not available" if day.weekday() == 2 else f"{read - wrong:,}"
    lines = [["Invoices read", f"{read:,}"], ["Matched", matched], ["Business Exceptions", wrong]]
    inner = "".join(f"<tr><td>{a}</td><td><b>{b}</b></td></tr>" for a, b in lines)
    return (
        f"RPA summary {day:%d.%m.%Y}",
        f'<table width="600"><tr><td><p>Invoice Matcher completed at 18:0{rng.randint(1, 9)}.</p>'
        f'<table cellpadding="4">{inner}</table></td></tr></table>',
    )


def _stock_check(day: date, rng: random.Random) -> tuple[str, str]:
    shops, gaps = rng.randint(28, 34), rng.randint(0, 40)
    text = f"Stock Check has visited all shops. Shops: {shops}. Empty shelves: {gaps}. Orders sent: {gaps * 3}."
    return f"Stock Check {day:%d %b}", f"<p>{text}</p>"


class Demo:
    """This week and the two before it. The same week always has the same numbers."""

    name = "Demo"

    def __init__(self, today: date | None = None):
        self.today = today or date.today()
        self._mails = [mail for back in (2, 1, 0) for mail in self._week(monday(self.today) - timedelta(weeks=back))]

    def _week(self, start: date) -> list[Email]:
        mails = []
        for offset in range(7):
            day = start + timedelta(days=offset)
            for robot, (make, hour, days) in enumerate(
                [(_claim_scrub, 7, range(6)), (_invoice_matcher, 18, range(5)), (_stock_check, 9, range(5))]
            ):
                # The first robot forgot to write on Thursday
                if offset not in days or day > self.today or (robot == 0 and offset == 3):
                    continue
                rng = random.Random(f"{day}-{robot}")
                subject, html = make(day, rng)
                moment = datetime.combine(day, time(hour, rng.randint(0, 40)))
                sender = "Robots <robots@example.com>"
                mails.append(Email(f"demo-{day}-{robot}", moment, subject, sender, html, ""))
        return mails

    def between(self, folder, first, last):
        return [mail for mail in self._mails if first <= mail.received.date() <= last]

    def recent(self, folder, count=40):
        return sorted(self._mails, key=lambda mail: mail.received, reverse=True)[:count]

    def one(self, email_id):
        for mail in self._mails:
            if mail.id == email_id:
                return mail
        raise SourceError("This email does not exist any more.")
