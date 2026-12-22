"""Reading a WhatsApp chat export (`.txt`) into messages (SPEC F0.4). No database: bytes in,
messages out, so it's easy to test and the preview can run it without saving anything.

Phones export in two shapes, and both are read:

    22/12/2026, 14:05 - Dana Whitfield: Is the churn figure monthly?      (Android)
    [22/12/2026, 14:05:12] Dana Whitfield: Is the churn figure monthly?   (iPhone)

Dates can be day-first or month-first, with 2- or 4-digit years, and times 24-hour or with
AM/PM. A line that doesn't start like that continues the message above it (a message with line
breaks). A dated line with no "name: " is a system notice ("Messages are end-to-end
encrypted", "Dana joined") and is skipped.

When every date in a file could be read either way (03/04/2026), the file can't say which it
is: the caller must ask the broker once (SPEC §7) and parse again with `day_first` set.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

PARSER_VERSION = "chat_export.v1"  # stored with every import; bump when the reading changes
MAX_BYTES = 2_000_000  # larger files will go through the job queue (SPEC F0.4), not yet built

# Invisible marks phones put around names and numbers, and the odd spaces they use in times.
_INVISIBLE = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\ufeff"))
_SPACES = {ord("\u202f"): " ", ord("\u00a0"): " "}

_LINE = re.compile(
    r"^\[?(?P<date>\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),?\s"
    r"(?P<time>\d{1,2}[:.]\d{2}(?:[:.]\d{2})?)"
    r"(?:\s?(?P<ampm>[AaPp]\.?\s?[Mm]\.?))?"
    r"\]?\s(?:-\s)?(?P<rest>.*)$"
)
_PHONE = re.compile(r"^\+?[\d\s().-]{7,}$")
_ATTACHED = (
    re.compile(r"^<attached: (?P<name>[^>]+)>$"),  # iPhone
    re.compile(r"^(?P<name>\S.*\.\w{2,5}) \(file attached\)$"),  # Android, with media
)
_OMITTED = "<Media omitted>"  # Android, without media
_EDITED = "<This message was edited>"
_DELETED = {"This message was deleted", "You deleted this message"}


@dataclass(frozen=True)
class ChatMessage:
    line: int  # the line it starts on, counted from 1
    sender: str  # as written in the file: a contact name or a phone number
    sent_at: datetime  # read as sim time (UTC)
    text: str  # continuation lines joined with "\n"; empty for a bare attachment
    attachment: str | None  # a file name; "" when the export left media out; None for none
    external_id: str  # stable id for de-duplication across overlapping exports


@dataclass(frozen=True)
class Sender:
    label: str  # as written in the file
    messages: int
    is_phone: bool  # the label is a phone number, not a saved contact name


@dataclass
class ParsedChat:
    messages: list[ChatMessage] = field(default_factory=list)
    needs_date_order: bool = False  # every date reads both ways: ask, then parse again
    problems: list[str] = field(default_factory=list)  # lines that couldn't be read, and why
    skipped: int = 0  # system notices and deleted messages

    @property
    def senders(self) -> list[Sender]:
        """Everyone who wrote, most messages first."""
        counts: dict[str, int] = {}
        for m in self.messages:
            counts[m.sender] = counts.get(m.sender, 0) + 1
        ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        return [Sender(label, n, is_phone(label)) for label, n in ordered]


def is_phone(label: str) -> bool:
    """Whether a sender label is a phone number (an unsaved contact), not a name."""
    return bool(_PHONE.match(label)) and len(re.sub(r"\D", "", label)) >= 7


@dataclass
class _Draft:
    """A message while its continuation lines are still being collected."""

    line: int
    sender: str
    date: str
    time: str
    ampm: str | None
    lines: list[str]


def parse_chat_export(raw: bytes, *, day_first: bool | None = None) -> ParsedChat:
    """Read an export. `day_first` is only needed when the file's dates read both ways."""
    result = ParsedChat()
    if len(raw) > MAX_BYTES:
        result.problems.append("This file is over 2 MB: larger exports aren't supported yet.")
        return result
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.problems.append("This file isn't UTF-8 text: is it a chat export?")
        return result

    drafts: list[_Draft] = []
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.translate(_INVISIBLE).translate(_SPACES).rstrip()
        match = _LINE.match(line)
        if match is None:
            if drafts:
                drafts[-1].lines.append(line)
            elif line.strip():
                result.problems.append(f"Line {number}: doesn't look like a chat message.")
            continue
        sender, sep, body = match["rest"].partition(": ")
        if not sep:  # a dated line with no "name: ": a system notice
            result.skipped += 1
            continue
        drafts.append(
            _Draft(number, sender.strip(), match["date"], match["time"], match["ampm"], [body])
        )

    order = _date_order(drafts, day_first)
    if order is None:
        result.needs_date_order = True
        return result
    if order == "mixed":
        result.problems.append(
            "Some dates are day-first and some month-first: is this one chat's export?"
        )
        return result

    seen: dict[str, int] = {}  # identical messages (same sender, minute, text) get counted apart
    for d in drafts:
        when = _when(d, order)
        if when is None:
            result.problems.append(f"Line {d.line}: the date or time can't be read.")
            continue
        body, attachment = _attachment("\n".join(d.lines).strip())
        if body in _DELETED:
            result.skipped += 1
            continue
        key = f"{d.sender}\x1f{when.isoformat()}\x1f{body}\x1f{attachment or ''}"
        seen[key] = seen.get(key, 0) + 1
        digest = hashlib.sha256(f"{key}\x1f{seen[key]}".encode()).hexdigest()[:32]
        result.messages.append(ChatMessage(d.line, d.sender, when, body, attachment, digest))

    if not result.messages and not result.problems:
        result.problems.append("No messages found: is this a chat export?")
    return result


def _date_order(drafts: list[_Draft], day_first: bool | None) -> str | None:
    """ "dmy", "mdy" or "ymd" for the whole file; "mixed" if lines disagree; None if unknown.

    A part over 12 can only be a day, so one such line settles the file. Year-first dates
    (2026-12-22) are always year-month-day.
    """
    if not drafts:
        return "dmy"  # nothing to read; the order doesn't matter
    parts = [re.split(r"[./-]", d.date) for d in drafts]
    if all(len(p[0]) == 4 for p in parts):
        return "ymd"
    first_is_day = any(int(p[0]) > 12 for p in parts)
    second_is_day = any(int(p[1]) > 12 for p in parts)
    if first_is_day and second_is_day:
        return "mixed"
    if first_is_day:
        return "dmy"
    if second_is_day:
        return "mdy"
    if day_first is None:
        return None
    return "dmy" if day_first else "mdy"


def _when(d: _Draft, order: str) -> datetime | None:
    """The message's time as an aware UTC datetime, or None if it isn't a real date."""
    a, b, c = (int(p) for p in re.split(r"[./-]", d.date))
    year, month, day = {"dmy": (c, b, a), "mdy": (c, a, b), "ymd": (a, b, c)}[order]
    if year < 100:
        year += 2000
    hour, minute, *rest = (int(p) for p in re.split(r"[:.]", d.time))
    if d.ampm is not None:
        if not 1 <= hour <= 12:
            return None
        pm = d.ampm.lower().startswith("p")
        hour = hour % 12 + (12 if pm else 0)
    try:
        return datetime(year, month, day, hour, minute, rest[0] if rest else 0, tzinfo=UTC)
    except ValueError:  # 31/02, 25:00 ...
        return None


def _attachment(body: str) -> tuple[str, str | None]:
    """Split an attachment marker off a message: (text left, file name or "" or None)."""
    body = body.replace(_EDITED, "").strip()
    first, _, after = body.partition("\n")
    if first == _OMITTED:
        return after.strip(), ""
    for pattern in _ATTACHED:
        match = pattern.match(first)
        if match:
            return after.strip(), match["name"].strip()
    return body, None
