"""The page for this computer. It only answers requests from this computer, and sends nothing anywhere."""

import json
import re
import webbrowser
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import config, excel
from .collect import Week, belongs, collect, tidy
from .content import read_content
from .dates import week_of
from .extract import read_fields, suggest_field, used_places
from .numbers import find_numbers
from .sources import Email, Source, SourceError

WEB = Path(__file__).parent / "web"
TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATE_WORD = re.compile(
    r"(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|oct(ober)?|nov(ember)?|"
    r"dec(ember)?|(mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?)[.,]?",
    re.IGNORECASE,
)

LIMIT = 200_000  # Bytes of a request


class BadRequest(Exception):
    pass


def fixed_words(subject: str) -> str:
    """The longest part of a subject that is the same every day: "Claim Scrub finished 10 Nov 2026"."""
    parts, words = [], []
    for word in [*subject.split(), None]:
        changes = word is None or re.search(r"\d", word) or DATE_WORD.fullmatch(word)
        if changes or not re.search(r"\w", word):
            parts.append(" ".join(words))
            words = []
        else:
            words.append(word.strip(",;:"))
    return max(parts, key=len)


class App:
    """Everything the page can ask for, without the details of the web."""

    def __init__(self, open_source, processes: dict[str, dict], path: Path | None):
        self._open = open_source
        self._source: Source | None = None
        self.processes = dict(processes)
        self.path = path  # None: changes are forgotten at the end

    @property
    def source(self) -> Source:
        if not self._source:
            self._source = self._open()
        return self._source

    def _process(self, key: str) -> dict:
        if key not in self.processes:
            raise BadRequest("This process does not exist any more.")
        return self.processes[key]

    def state(self) -> dict:
        names = [{"key": key, "name": p.get("display_name") or key, "config": p} for key, p in self.processes.items()]
        return {
            "processes": names,
            "today": date.today().isoformat(),
            "demo": self.path is None,
            "source": self.source.name,
        }

    def week(self, key: str, day: date) -> dict:
        today = date.today()
        first, last = week_of(day)
        chosen = {key: self._process(key)}
        [week] = collect(self.source, chosen, first, last)
        [before] = collect(self.source, chosen, first - timedelta(days=7), last - timedelta(days=7))
        # Only compare days that are over in both weeks
        same = [old for old, new in zip(before.days, week.days, strict=True) if new.date <= today]
        previous = None
        if any(old.readings for old in same):
            previous = {name: tidy(sum(old.values.get(name) or 0 for old in same)) for name in week.fields}
        return {
            "key": key,
            "name": week.name,
            "first": first.isoformat(),
            "last": last.isoformat(),
            "fields": week.fields,
            "totals": week.totals,
            "previous": previous,
            "complete": last <= today,
            "days": [self._day(day, today) for day in week.days],
        }

    @staticmethod
    def _day(day, today: date) -> dict:
        return {
            "date": day.date.isoformat(),
            "state": day.state(today),
            "missing": day.missing,
            "values": day.values,
            "readings": [
                {"id": r.email.id, "subject": r.email.subject, "time": f"{r.email.received:%H:%M}", "values": r.values}
                for r in day.readings
            ],
        }

    def emails(self, folder: str) -> list[dict]:
        return [self._head(mail) for mail in self.source.recent(folder)]

    @staticmethod
    def _head(mail: Email) -> dict:
        moment = mail.received.isoformat(timespec="minutes")
        return {"id": mail.id, "subject": mail.subject, "sender": mail.sender, "received": moment}

    def email(self, email_id: str, key: str | None = None) -> dict:
        """The email as tables and lines, with the place of every number. The HTML itself is never shown."""
        mail = self.source.one(email_id)
        content = read_content(mail.html, mail.text)

        def cell(text):
            return {"text": text, "numbers": [[start, end] for start, end, _ in find_numbers(text)]}

        blocks = [
            cell(b) if isinstance(b, str) else [[cell(text) for text in row] for row in b] for b in content.blocks
        ]
        used = used_places(content, self._process(key)["fields"]) if key else {}
        return {
            **self._head(mail),
            "words": fixed_words(mail.subject),
            "blocks": blocks,
            "used": {",".join(map(str, place)): name for place, name in used.items()},
        }

    def suggest(self, email_id: str, block: int, row: int, column: int, start: int) -> dict:
        mail = self.source.one(email_id)
        content = read_content(mail.html, mail.text)
        try:
            field = suggest_field(content, block, row, column, start)
        except IndexError as error:
            raise BadRequest("There is no number at this place.") from error
        return {"field": field, "value": read_fields(content, [field])[field["name"]] if field else None}

    def try_out(self, process: dict) -> dict:
        """What the last emails would give with this configuration, before it is saved."""
        config.check_process("new", process)
        recent = self.source.recent(process.get("folder") or "Inbox")
        found = []
        for mail in recent:
            content = read_content(mail.html, mail.text)
            if belongs(mail, content, process):
                found.append({**self._head(mail), "values": read_fields(content, process["fields"])})
        return {"looked": len(recent), "found": found}

    def save(self, key: str | None, process: dict) -> dict:
        key = key or config.make_key(process.get("display_name") or "", self.processes)
        self._store({**self.processes, key: process})
        return {"key": key}

    def delete(self, key: str) -> dict:
        self._process(key)
        self._store({other: process for other, process in self.processes.items() if other != key})
        return {}

    def _store(self, processes: dict[str, dict]) -> None:
        for key, process in processes.items():
            config.check_process(key, process)
        if self.path:
            config.save(processes, self.path)
        self.processes = processes

    def report(self, key: str, day: date) -> tuple[str, bytes]:
        first, last = week_of(day)
        chosen = {key: self._process(key)} if key else self.processes
        weeks: list[Week] = collect(self.source, chosen, first, last)
        file = BytesIO()
        excel.build(weeks).save(file)
        return f"{re.sub(r'[^A-Za-z0-9_-]+', '_', key or 'week')}_{first}_to_{last}.xlsx", file.getvalue()


def make_handler(app: App, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, status: int, kind: str, body: bytes, **headers):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
            )
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, status=200):
            self._send(status, "application/json", json.dumps(data).encode())

        def _allowed(self) -> bool:
            """Other websites in the same browser must not read emails through this page."""
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (origin is None or urlsplit(origin).netloc in hosts)

        def _answer(self, work):
            if not self._allowed():
                return self._json({"error": "Not allowed."}, 403)
            try:
                return work()
            except (BadRequest, config.ConfigError) as error:
                return self._json({"error": str(error)}, 400)
            except SourceError as error:
                return self._json({"error": str(error)}, 503)
            except (KeyError, TypeError, ValueError):
                return self._json({"error": "The request is not complete."}, 400)
            except Exception as error:  # The page has to show it, and the next request should still work
                return self._json({"error": f"Something went wrong: {error}"}, 500)

        def do_GET(self):
            self._answer(self._get)

        def _get(self):
            url = urlsplit(self.path)
            ask = {name: values[0] for name, values in parse_qs(url.query).items()}
            match url.path:
                case "/api/state":
                    self._json(app.state())
                case "/api/week":
                    self._json(app.week(ask["process"], date.fromisoformat(ask["day"])))
                case "/api/emails":
                    self._json(app.emails(ask.get("folder", "Inbox")))
                case "/api/email":
                    self._json(app.email(ask["id"], ask.get("process")))
                case "/api/report":
                    name, body = app.report(ask.get("process", ""), date.fromisoformat(ask["day"]))
                    self._send(200, XLSX, body, Content_Disposition=f'attachment; filename="{name}"')
                case path:
                    self._file(path)

        def _file(self, path: str):
            files = {f"/{file.relative_to(WEB).as_posix()}": file for file in WEB.rglob("*") if file.suffix in TYPES}
            file = files.get("/index.html" if path == "/" else path)
            if not file:
                return self._json({"error": "Not found."}, 404)
            kind = TYPES[file.suffix]
            return self._send(200, f"{kind}; charset=utf-8" if kind.startswith("text") else kind, file.read_bytes())

        def do_POST(self):
            # Always read it, also if the answer is no: otherwise Windows cuts the connection
            size = self.headers.get("Content-Length") or ""
            self._body = self.rfile.read(min(int(size), LIMIT)) if size.isdigit() else b""
            self._answer(self._post)

        def _post(self):
            if self.headers.get("Content-Type") != "application/json":
                raise BadRequest("Only JSON.")
            data = json.loads(self._body)
            match self.path:
                case "/api/suggest":
                    self._json(
                        app.suggest(data["id"], *(int(data[name]) for name in ("block", "row", "column", "start")))
                    )
                case "/api/try":
                    self._json(app.try_out(data["process"]))
                case "/api/save":
                    self._json(app.save(data.get("key"), data["process"]))
                case "/api/delete":
                    self._json(app.delete(data["key"]))
                case _:
                    self._json({"error": "Not found."}, 404)

    return Handler


def serve(open_source, processes: dict[str, dict], path: Path | None, port: int, browser: bool) -> int:
    app = App(open_source, processes, path)
    # One request after the other, because Outlook only talks to the thread that opened it
    server = HTTPServer(("127.0.0.1", port), None)
    port = server.server_port
    server.RequestHandlerClass = make_handler(app, port)
    address = f"http://127.0.0.1:{port}"
    print(f"Weekly Rollup: {address}\nPress Ctrl+C to stop.", flush=True)
    if browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
