"""Reading one email file (`.eml`) into what it says, without what it quotes (SPEC F0.4).

Parse only, for now: the golden scenarios use it (step 2), and the email import and the mail
sync will (step 6). Uses Python's own `email` package, no extra dependency.

The text is the email's plain-text part (or its HTML part with the tags taken out), minus:
- the quoted earlier messages: "On Tue, 12 Jan … wrote:" and everything after it, the
  "-----Original Message-----" or "From: … Sent: …" block some mail apps add instead, and any
  line starting with ">";
- the signature after a "-- " line.
Quoted text has to go, or a question asked once would be found again in every reply that quotes
it, and counted twice (SPEC §7, "email thread with quoted replies").
"""

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime

MAX_BYTES = 2_000_000  # like chat exports; larger files will go through the job queue


class CantRead(ValueError):
    """The file isn't an email this reader understands."""


@dataclass(frozen=True)
class Email:
    message_id: str | None  # the Message-ID header: an email's external id
    sender_name: str
    sender_address: str  # lowercased
    sent_at: datetime  # UTC
    subject: str
    text: str  # what this email says, quotes and signature removed
    attachments: tuple[str, ...]  # file names


def read_email(raw: bytes) -> Email:
    """One `.eml` file. Raises CantRead when it's too big or has no sender or date."""
    if len(raw) > MAX_BYTES:
        raise CantRead("This file is over 2 MB: larger emails aren't supported yet.")
    message = BytesParser(policy=policy.default).parsebytes(raw)
    assert isinstance(message, EmailMessage)  # what policy.default always gives
    name, address = parseaddr(str(message.get("From", "")))
    if not address:
        raise CantRead("This email has no sender (From).")
    return Email(
        message_id=_header(message, "Message-ID"),
        sender_name=name,
        sender_address=address.lower(),
        sent_at=_sent_at(message),
        subject=_header(message, "Subject") or "",
        text=strip_quoted(_body(message)),
        attachments=tuple(
            part.get_filename() or "" for part in message.iter_attachments() if part.get_filename()
        ),
    )


def strip_quoted(text: str) -> str:
    """The new part of an email: up to the first quote marker, without ">" lines or signature."""
    text = text.replace("\r\n", "\n")
    for marker in _QUOTE_STARTS:
        if found := marker.search(text):
            text = text[: found.start()]
    lines = [line for line in text.split("\n") if not line.lstrip().startswith(">")]
    if "-- " in lines:  # the signature delimiter: two dashes and a space, on its own line
        lines = lines[: lines.index("-- ")]
    return "\n".join(lines).strip()


# Where the quoted earlier messages start, as common mail apps write it.
_QUOTE_STARTS = (
    # "On Tue, 12 Jan 2027 at 09:30, Dana Whitfield <dana@…> wrote:", sometimes over 2-3 lines
    re.compile(r"^On\s[^\n]*(?:\n[^\n]*){0,2}?\bwrote:\s*$", re.MULTILINE),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}\s*$", re.MULTILINE | re.IGNORECASE),
    # "From: Dana …" followed within a few lines by "Sent:" or "Date:"
    re.compile(r"^From:[^\n]*\n(?:[^\n]*\n){0,3}?(?:Sent|Date):", re.MULTILINE),
    re.compile(r"^_{10,}\s*$", re.MULTILINE),  # a long underline before the quoted message
)


def _body(message: EmailMessage) -> str:
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    content = part.get_content()
    if part.get_content_type() == "text/html":
        content = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", content)
        content = html.unescape(re.sub(r"<[^>]+>", "", content))
    return content


def _sent_at(message: EmailMessage) -> datetime:
    """The Date header in UTC. Without a time zone, it's read as UTC, like chat exports."""
    raw = _header(message, "Date")
    if not raw:
        raise CantRead("This email has no date.")
    try:
        sent = parsedate_to_datetime(raw)
    except (TypeError, ValueError) as exc:
        raise CantRead(f"This email's date can't be read: {raw}") from exc
    return sent.replace(tzinfo=UTC) if sent.tzinfo is None else sent.astimezone(UTC)


def _header(message: EmailMessage, name: str) -> str | None:
    value = message.get(name)
    return str(value).strip() if value is not None else None
