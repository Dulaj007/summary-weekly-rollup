"""From emails to the week, the Excel file and the command line."""

import json
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from rollup import config, excel
from rollup.cli import main, make_parser, pick_days
from rollup.collect import collect
from rollup.demo import PROCESSES, Demo
from rollup.sources import Email, Folder, Outlook, SourceError

MONDAY, SUNDAY = date(2026, 11, 9), date(2026, 11, 15)
TODAY = date(2026, 11, 13)
BOT = {
    "display_name": "Claims / Billing",
    "subject_contains": "claims done",
    "fields": [{"name": "Total", "label": "Total"}, {"name": "Failed", "label": "Failed"}],
}


def mail(day, hour, text, subject="Claims done", sender="Bot <bot@example.com>"):
    return Email(f"{day}-{hour}", datetime(2026, 11, day, hour), subject, sender, "", text)


class Fake:
    def __init__(self, *mails):
        self.mails = list(mails)

    def between(self, folder, first, last):
        return [m for m in self.mails if first <= m.received.date() <= last]


MAILS = Fake(
    mail(9, 7, "Total: 40\nFailed: 2"),
    mail(9, 19, "Total: 10\nFailed: 1"),
    mail(10, 7, "Total: 20"),  # no number of failures
    mail(12, 7, "Total: 0.1\nFailed: 0"),
    mail(12, 8, "Total: 0.2\nFailed: 0"),
    mail(12, 9, "Total: 999", subject="Something else"),
)


def week(process=BOT, source=MAILS):
    return collect(source, {"bot": process}, MONDAY, SUNDAY)[0]


def test_days_are_added_up_and_gaps_are_visible():
    result = week()
    assert [day.values["Total"] for day in result.days] == [50, 20, None, 0.3, None, None, None]
    assert [day.state(TODAY) for day in result.days] == [
        "complete",
        "incomplete",
        "missing",
        "complete",
        "waiting",
        "later",
        "later",
    ]
    assert result.totals == {"Total": 70.3, "Failed": 3}
    assert result.problems(TODAY) == ["Tue 2026-11-10: Failed not found in the email", "Wed 2026-11-11: no email"]


def test_only_the_last_email_of_a_day():
    assert week({**BOT, "repeat": "last"}).totals["Total"] == 10 + 20 + 0.2


def test_days_without_an_email_can_be_normal():
    result = week({**BOT, "days": ["mon", "tue", "thu"]})
    assert result.days[2].state(TODAY) == "free"


@pytest.mark.parametrize(
    ("condition", "emails"),
    [
        ({"subject_contains": "CLAIMS  done"}, 5),
        ({"sender_contains": "bot@example.com"}, 6),
        ({"match_text": "failed: 2"}, 1),
        ({"subject_contains": "claims done", "sender_contains": "other@example.com"}, 0),
    ],
)
def test_which_emails_belong_to_a_process(condition, emails):
    assert week({"fields": BOT["fields"], **condition}).emails == emails


def test_excel(tmp_path):
    path = excel.write([week()], tmp_path / "new" / "week.xlsx")
    book = load_workbook(path)
    sheet = book["Claims - Billing"]
    assert sheet["A5"].value == datetime(2026, 11, 9) and sheet["B5"].value == 2 and sheet["C5"].value == 50
    assert sheet["D6"].value is None and sheet["E6"].value == "Not found: Failed"
    assert [cell.value for cell in sheet[12]][:4] == ["Total", 5, 70.3, 3]
    assert [row[4].value for row in book["Emails"].iter_rows(min_row=2, max_row=6)] == [40, 2, 10, 1, 20]


def test_excel_with_all_processes(tmp_path):
    formula = {**BOT, "display_name": "Claims * Billing"}
    source = Fake(mail(9, 7, "Total: 1\nFailed: 0", subject='=HYPERLINK("x") claims done'))
    weeks = collect(source, {"a": BOT, "b": formula}, MONDAY, SUNDAY)
    book = load_workbook(excel.write(weeks, tmp_path / "all.xlsx"))
    assert book.sheetnames == ["Overview", "Claims - Billing", "Claims - Billing 2", "Emails"]
    assert [cell.value for cell in book["Overview"]["B"][4:6]] == [1, 0]
    assert book["Emails"]["C2"].data_type == "s"


def test_excel_file_is_open(tmp_path, monkeypatch):
    from openpyxl import Workbook

    save = Workbook.save

    def locked(book, path):
        if path.name == "week.xlsx":
            raise PermissionError
        save(book, path)

    monkeypatch.setattr(Workbook, "save", locked)
    assert excel.write([week()], tmp_path / "week.xlsx").name == "week (2).xlsx"


# ---- Dates


@pytest.mark.parametrize(
    ("options", "first", "last"),
    [
        ([], date(2026, 11, 9), date(2026, 11, 15)),
        (["--last-week"], date(2026, 11, 2), date(2026, 11, 8)),
        (["--date", "2027-01-01"], date(2026, 12, 28), date(2027, 1, 3)),
        (["--date", "2026-W01"], date(2025, 12, 29), date(2026, 1, 4)),
        (["--start", "2026-11-09", "--end", "2026-11-16"], date(2026, 11, 9), date(2026, 11, 15)),
        (["--start", "2026-11-03"], date(2026, 11, 3), date(2026, 11, 9)),
    ],
)
def test_pick_days(options, first, last):
    assert pick_days(make_parser().parse_args(options), TODAY) == (first, last)


@pytest.mark.parametrize("options", [["--end", "2026-11-16"], ["--start", "2026-11-16", "--end", "2026-11-16"]])
def test_impossible_days(options):
    with pytest.raises(config.ConfigError):
        pick_days(make_parser().parse_args(options), TODAY)


# ---- Configuration


@pytest.mark.parametrize(
    ("change", "text"),
    [
        ({"subject_contains": ""}, "to find its emails"),
        ({"fields": []}, "no fields"),
        ({"fields": [{"name": "Total"}]}, '"label" is missing'),
        ({"fields": [{"name": "Total", "mode": "table"}]}, '"mode" has to be'),
        ({"fields": BOT["fields"][:1] * 2}, "same name"),
        ({"days": ["monday"]}, '"days"'),
    ],
)
def test_wrong_configuration_says_what_is_wrong(change, text):
    with pytest.raises(config.ConfigError, match=text):
        config.check_process("bot", {**BOT, **change})


def test_save_and_load(tmp_path):
    path = tmp_path / "config" / "processes.json"
    assert config.load(path) == {}
    config.save({"bot": BOT}, path)
    assert config.load(path) == {"bot": BOT}
    path.write_text("{", encoding="utf-8")
    with pytest.raises(config.ConfigError, match="not valid JSON"):
        config.load(path)


def test_keys():
    assert config.make_key("Claim Scrub (new)") == "claim_scrub_new"
    assert config.make_key("Claim Scrub", ["claim_scrub"]) == "claim_scrub_2"


# ---- Saved emails


def test_folder_with_saved_emails(tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "one.eml").write_bytes(
        b"From: Bot <bot@example.com>\r\nSubject: =?utf-8?Q?Claims_done_=E2=80=93_Tuesday?=\r\n"
        b"Date: Tue, 10 Nov 2026 12:00:00 +0000\r\nMIME-Version: 1.0\r\n"
        b'Content-Type: multipart/alternative; boundary="x"\r\n\r\n--x\r\nContent-Type: text/plain\r\n\r\nTotal: 1\r\n'
        b"--x\r\nContent-Type: text/html\r\n\r\n<p>Total: 42</p>\r\n--x--\r\n"
    )
    (tmp_path / "broken.eml").write_bytes(b"\xff\xfe nothing")
    source = Folder(tmp_path)
    [found] = source.between("Inbox", MONDAY, SUNDAY)
    assert found.subject == "Claims done \u2013 Tuesday" and found.id == "in/one.eml"
    assert week(source=source).totals["Total"] == 42
    assert source.one("in/one.eml") == found
    with pytest.raises(SourceError):
        source.one("../secret.eml")
    with pytest.raises(SourceError):
        Folder(tmp_path / "nowhere")


# ---- Outlook, without Outlook


class Thing:
    def __init__(self, **values):
        self.__dict__.update(values)


class Items(list):
    def Sort(self, name, descending=False):
        self.sort(key=lambda item: item.ReceivedTime, reverse=descending)

    def Restrict(self, text):
        self.asked.append(text)
        return self

    asked: list = []  # noqa: RUF012


def item(day, **more):
    values = {
        "Class": 43,
        "EntryID": f"id-{day}",
        "ReceivedTime": datetime(2026, 11, day, 7),
        "Subject": "Claims done",
        "SenderName": "Bot",
    }
    return Thing(
        **{
            **values,
            "SenderEmailType": "SMTP",
            "SenderEmailAddress": "bot@example.com",
            "HTMLBody": "",
            "Body": "Total: 1",
            **more,
        }
    )


def outlook(*items):
    reports = Thing(Name="Reports", Folders=[], Items=Items(items))
    inbox = Thing(Name="Posteingang", Folders=[reports], Items=Items())
    shared = Thing(Name="team@example.com", Folders=[Thing(Name="Inbox", Folders=[], Items=Items())], Items=Items())
    space = Thing(Folders=[shared], GetDefaultFolder=lambda number: inbox, GetItemFromID=lambda key: items[0])
    return Outlook(space, lambda moment: f"{moment:%d.%m.%Y %H:%M}")


def test_outlook_reads_only_emails_of_these_days():
    source = outlook(item(16), item(9), item(8), item(10, Class=53))
    assert [m.received.day for m in source.between("Inbox/reports", MONDAY, SUNDAY)] == [9]
    assert Items.asked[-1] == "[ReceivedTime] >= '08.11.2026 00:00' AND [ReceivedTime] < '17.11.2026 00:00'"
    assert [m.received.day for m in source.recent("Inbox/Reports", 2)] == [16, 9]


def test_outlook_addresses_inside_of_a_company():
    internal = {"SenderEmailType": "EX", "SenderEmailAddress": "/O=EXCHANGELABS/CN=123"}
    accessor = Thing(GetProperty=lambda name: "bot@example.com")
    source = outlook(item(9, **internal, PropertyAccessor=accessor), item(10, **internal))
    assert [m.sender for m in source.between("Inbox/Reports", MONDAY, SUNDAY)] == [
        "Bot <bot@example.com>",
        "Bot </O=EXCHANGELABS/CN=123>",
    ]


def test_outlook_folder_that_does_not_exist():
    with pytest.raises(SourceError, match=r'no folder "Report" in "Posteingang"\. Folders there: Reports'):
        outlook().between("Inbox/Report", MONDAY, SUNDAY)
    assert outlook().between("team@example.com/Inbox", MONDAY, SUNDAY) == []


# ---- The command line


def test_demo_report(tmp_path, capsys):
    file = tmp_path / "demo.xlsx"
    assert main(["--demo", "--all", "--last-week", "--output", str(file)]) == 0
    text = capsys.readouterr().out
    assert "no email" in text and "Matched not found" in text and str(file) in text
    assert load_workbook(file).sheetnames == ["Overview", "Claim Scrub", "Invoice Matcher", "Emails"]


def test_demo_numbers_are_right():
    """The totals of the demo have to be the sums of its own tables."""
    demo = Demo(TODAY)
    [claims] = collect(demo, {"claim_scrub": PROCESSES["claim_scrub"]}, date(2026, 11, 2), date(2026, 11, 8))
    by_rows = [{**field, "aggregate": "sum_rows"} for field in PROCESSES["claim_scrub"]["fields"]]
    [again] = collect(
        demo, {"x": {**PROCESSES["claim_scrub"], "fields": by_rows}}, date(2026, 11, 2), date(2026, 11, 8)
    )
    assert claims.totals == again.totals and claims.totals["Total"] > 0


def test_messages_instead_of_crashes(tmp_path, capsys):
    path = tmp_path / "processes.json"
    path.write_text(json.dumps({"processes": {"bot": BOT}}), encoding="utf-8")
    assert main(["--config", str(path), "--process", "claims", "--source", str(tmp_path)]) == 2
    assert "Unknown process claims. There are: bot." in capsys.readouterr().err
    assert main(["--config", str(path), "--all", "--source", str(tmp_path)]) == 1
    assert "No emails found" in capsys.readouterr().out
    assert main(["--last-week", "--config", str(path)]) == 2
