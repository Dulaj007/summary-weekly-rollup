"""The page asks the server over the network, like a browser."""

import json
import threading
from datetime import date, timedelta
from http.client import HTTPConnection
from http.server import HTTPServer
from io import BytesIO
from urllib.parse import urlencode

import pytest
from openpyxl import load_workbook

from rollup import config
from rollup.demo import PROCESSES, Demo
from rollup.server import App, fixed_words, make_handler
from rollup.sources import SourceError

LAST_WEEK = (date.today() - timedelta(days=7)).isoformat()


@pytest.fixture
def ask(tmp_path):
    app = App(Demo, PROCESSES, tmp_path / "processes.json")
    server = HTTPServer(("127.0.0.1", 0), None)
    server.RequestHandlerClass = make_handler(app, server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def request(path, data=None, headers=None, **query):
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        body = None if data is None else json.dumps(data)
        kind = {"Content-Type": "application/json"} if data is not None else {}
        address = f"{path}?{urlencode(query)}" if query else path
        connection.request("GET" if data is None else "POST", address, body, {**kind, **(headers or {})})
        response = connection.getresponse()
        content = response.read()
        connection.close()
        return response.status, json.loads(content) if response.getheader(
            "Content-Type"
        ) == "application/json" else content

    request.app, request.path = app, tmp_path / "processes.json"
    yield request
    server.shutdown()
    server.server_close()


def test_week(ask):
    status, week = ask("/api/week", process="claim_scrub", day=LAST_WEEK)
    assert status == 200 and len(week["days"]) == 7 and week["complete"]
    assert week["days"][3]["state"] == "missing"
    assert week["totals"]["Total"] == sum(day["values"]["Total"] or 0 for day in week["days"])
    assert set(week["previous"]) == set(week["fields"])


def test_add_a_process_by_clicking_on_numbers(ask):
    _, emails = ask("/api/emails")
    mail = next(mail for mail in emails if mail["subject"].startswith("Stock Check"))
    _, email = ask("/api/email", id=mail["id"])
    assert email["words"] == "Stock Check"
    fields = []
    for start, _ in email["blocks"][0]["numbers"]:
        _, answer = ask("/api/suggest", {"id": mail["id"], "block": 0, "row": 0, "column": 0, "start": start})
        fields.append(answer["field"])
    assert [field["name"] for field in fields] == ["Shops", "Empty shelves", "Orders sent"]

    process = {"display_name": "Stock Check", "subject_contains": email["words"], "fields": fields}
    _, result = ask("/api/try", {"process": process})
    assert result["found"] and all(None not in found["values"].values() for found in result["found"])
    assert ask("/api/save", {"process": process}) == (200, {"key": "stock_check"})
    assert config.load(ask.path)["stock_check"] == process
    assert ask("/api/delete", {"key": "stock_check"})[0] == 200
    assert "stock_check" not in config.load(ask.path)


def test_report(ask):
    status, file = ask("/api/report", process="claim_scrub", day=LAST_WEEK)
    assert status == 200 and load_workbook(BytesIO(file)).sheetnames == ["Claim Scrub", "Emails"]
    assert "Overview" in load_workbook(BytesIO(ask("/api/report", day=LAST_WEEK)[1])).sheetnames


def test_other_websites_cannot_read_emails(ask):
    assert ask("/api/emails", headers={"Host": "evil.example"})[0] == 403
    assert ask("/api/emails", headers={"Origin": "https://evil.example"})[0] == 403
    assert ask("/api/delete", {"key": "claim_scrub"}, headers={"Content-Type": "text/plain"})[0] == 400


def test_errors_are_readable(ask):
    assert ask("/api/week", process="gone", day=LAST_WEEK) == (400, {"error": "This process does not exist any more."})
    assert ask("/api/week")[0] == 400
    assert ask("/api/save", {"process": {"display_name": "x"}})[0] == 400
    assert ask("/api/nothing")[0] == 404
    assert ask("/../server.py")[0] == 404
    status, page = ask("/")
    assert status == 200 and b"Weekly Rollup" in page

    def closed():
        raise SourceError("Outlook does not answer.")

    ask.app._source, ask.app._open = None, closed
    assert ask("/api/emails") == (503, {"error": "Outlook does not answer."})


@pytest.mark.parametrize(
    ("subject", "words"),
    [
        ("Claim Scrub finished 10 Nov 2026", "Claim Scrub finished"),
        ("[RPA] Monitor report, Monday 10.11.2026", "[RPA] Monitor report"),
        ("2026-11-10 - Marketing sync done", "Marketing sync done"),
        ("10/11", ""),
    ],
)
def test_fixed_words(subject, words):
    assert fixed_words(subject) == words
