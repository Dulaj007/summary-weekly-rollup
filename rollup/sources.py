"""Where the emails come from: the Outlook app, or a folder with saved emails."""

import contextlib
import email
import email.policy
import email.utils
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Protocol


class SourceError(Exception):
    """The emails cannot be read. The text is shown to the user."""


@dataclass(frozen=True)
class Email:
    id: str
    received: datetime  # In local time
    subject: str
    sender: str
    html: str
    text: str


class Source(Protocol):
    name: str

    def between(self, folder: str, first: date, last: date) -> list[Email]:
        """All emails of these days, the oldest first."""

    def recent(self, folder: str, count: int = 40) -> list[Email]:
        """The newest emails, the newest first."""

    def one(self, email_id: str) -> Email: ...


# ---- Outlook

INBOX = 6
MAIL = 43
SMTP_ADDRESS = "http://schemas.microsoft.com/mapi/proptag/0x5D01001F"


def outlook_time(moment: datetime) -> str:
    """Outlook reads dates in filters the way Windows shows them, so 11/09 can be in September."""
    import win32api

    user = 0x400
    moment = moment.replace(tzinfo=UTC)  # Otherwise Windows moves the time into another time zone
    return f"{win32api.GetDateFormat(user, 1, moment)} {win32api.GetTimeFormat(user, 2, moment)}"


class Outlook:
    """The Outlook app of this computer. It has to be installed and signed in."""

    name = "Outlook"

    def __init__(self, namespace=None, format_time=outlook_time):
        self._format = format_time
        self._space = namespace or self._connect()

    @staticmethod
    def _connect():
        if sys.platform != "win32":
            raise SourceError("Outlook only works on Windows. Use --source with a folder of saved .eml files.")
        try:
            import win32com.client

            return win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")
        except ImportError as error:
            raise SourceError("pywin32 is missing. Run: pip install -r requirements.txt") from error
        except Exception as error:
            raise SourceError(
                "Outlook does not answer. Open the classic Outlook app and sign in, "
                "or use --source with a folder of saved .eml files."
            ) from error

    def _folder(self, path: str):
        """ "Inbox", "Inbox/Reports", or "team@company.com/Inbox" for a shared mailbox."""
        parts = [part.strip() for part in (path or "Inbox").split("/") if part.strip()]
        mailbox = next((box for box in self._space.Folders if box.Name.casefold() == parts[0].casefold()), None)
        if mailbox:
            folder, parts = mailbox, parts[1:]
        else:
            folder = self._space.GetDefaultFolder(INBOX)
            if parts[0].casefold() == "inbox":
                parts = parts[1:]
        for part in parts:
            inner = {child.Name.casefold(): child for child in folder.Folders}
            if part.casefold() not in inner:
                names = ", ".join(sorted(child.Name for child in inner.values())) or "none"
                raise SourceError(f'There is no folder "{part}" in "{folder.Name}". Folders there: {names}.')
            folder = inner[part.casefold()]
        return folder

    @staticmethod
    def _sender(item) -> str:
        address = getattr(item, "SenderEmailAddress", "") or ""
        if getattr(item, "SenderEmailType", "") == "EX":
            # Inside of a company this is an internal path and not an address
            try:
                address = item.PropertyAccessor.GetProperty(SMTP_ADDRESS)
            except Exception:
                with contextlib.suppress(Exception):
                    address = item.Sender.GetExchangeUser().PrimarySmtpAddress
        return f"{getattr(item, 'SenderName', '') or ''} <{address}>".strip()

    def _read(self, item) -> Email:
        moment = item.ReceivedTime
        return Email(
            id=item.EntryID,
            received=datetime(moment.year, moment.month, moment.day, moment.hour, moment.minute),
            subject=item.Subject or "",
            sender=self._sender(item),
            html=item.HTMLBody or "",
            text=item.Body or "",
        )

    def between(self, folder, first, last):
        items = self._folder(folder).Items
        items.Sort("[ReceivedTime]")
        # Ask for one more day on both sides and check the days here, so the filter cannot cut off anything
        start = self._format(datetime.combine(first - timedelta(days=1), time()))
        end = self._format(datetime.combine(last + timedelta(days=2), time()))
        found = items.Restrict(f"[ReceivedTime] >= '{start}' AND [ReceivedTime] < '{end}'")
        emails = [self._read(item) for item in found if item.Class == MAIL]
        return [mail for mail in emails if first <= mail.received.date() <= last]

    def recent(self, folder, count=40):
        items = self._folder(folder).Items
        items.Sort("[ReceivedTime]", True)
        emails = []
        for item in items:
            if item.Class == MAIL:
                emails.append(self._read(item))
            if len(emails) == count:
                break
        return emails

    def one(self, email_id):
        try:
            return self._read(self._space.GetItemFromID(email_id))
        except Exception as error:
            raise SourceError("This email does not exist any more.") from error


# ---- Saved emails


class Folder:
    """A folder with saved emails (.eml), also in folders inside of it."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.name = self.path.name
        if not self.path.is_dir():
            raise SourceError(f"There is no folder {self.path}.")
        self._known: dict[Path, tuple[float, Email | None]] = {}

    def _parse(self, file: Path) -> Email | None:
        with file.open("rb") as stream:
            message = email.message_from_binary_file(stream, policy=email.policy.default)
        try:
            sent = message["date"].datetime
        except (AttributeError, TypeError, ValueError):
            return None
        if sent is None:
            return None
        if sent.tzinfo:
            sent = sent.astimezone().replace(tzinfo=None)

        def body(kind):
            part = message.get_body((kind,))
            try:
                return part.get_content() if part else ""
            except (LookupError, UnicodeError):
                return part.get_payload(decode=True).decode("utf-8", "replace")

        return Email(
            id=file.relative_to(self.path).as_posix(),
            received=sent,
            subject=str(message["subject"] or ""),
            sender=str(message["from"] or ""),
            html=body("html"),
            text=body("plain"),
        )

    def _all(self) -> list[Email]:
        known = {}
        for file in self.path.rglob("*.eml"):
            changed = file.stat().st_mtime
            old = self._known.get(file)
            known[file] = old if old and old[0] == changed else (changed, self._parse(file))
        self._known = known
        return sorted((mail for _, mail in known.values() if mail), key=lambda mail: mail.received)

    def between(self, folder, first, last):
        return [mail for mail in self._all() if first <= mail.received.date() <= last]

    def recent(self, folder, count=40):
        return self._all()[::-1][:count]

    def one(self, email_id):
        for mail in self._all():
            if mail.id == email_id:
                return mail
        raise SourceError("This email does not exist any more.")
