"""Shorthand quick-log parser (SPEC F0.3): one line of text in, a structured entry out.

    @daniel #acme-saas call in q:churn "wants the cohort sheet"
    @priya #larkfield pass:valuation "too pricey at 4x"

This step knows nothing about the database: `@daniel` stays the handle "daniel" and
`#acme-saas` the slug "acme-saas". Matching them to real buyers and deals is the resolver's
job. Nothing typed is ever dropped: anything that isn't shorthand joins the note, and the
token is marked with a problem so the preview can highlight it.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum

from dealdesk.models.events import Channel, Direction, EventType, PassReason

PARSER_VERSION = 1  # stored with every saved entry; bump when the rules change


class Kind(StrEnum):
    BUYER = "buyer"
    DEAL = "deal"
    TYPE = "type"
    DIRECTION = "direction"
    CHANNEL = "channel"
    TOPIC = "topic"
    CAMPAIGN = "campaign"
    NOTE = "note"  # quoted text
    UNKNOWN = "unknown"  # not shorthand (or not usable): kept in the note


@dataclass
class Token:
    text: str  # exactly as typed
    start: int  # character offsets in the line, for highlighting
    end: int
    kind: Kind
    value: str | None = None  # the cleaned-up value, e.g. "daniel" for "@Daniel"
    problem: str | None = None  # why the preview should highlight it


@dataclass
class Parsed:
    tokens: list[Token]
    buyer: str | None = None  # handle, without the @
    deal: str | None = None  # slug, without the #
    campaign: str | None = None
    type: EventType | None = None
    direction: Direction | None = None
    channel: Channel | None = None
    topic: str | None = None
    amount: int | None = None  # for offers
    pass_reason: PassReason | None = None
    note: str | None = None
    problems: list[str] = field(default_factory=list)  # entry-level, beyond single tokens

    @property
    def ok(self) -> bool:
        """Complete enough to save, once the buyer and deal are resolved."""
        return not self.problems


# Event words, and the event type each one means.
EVENT_WORDS = {
    "call": EventType.CALL,
    "msg": EventType.MESSAGE,
    "meeting": EventType.MEETING,
    "nda": EventType.NDA_SIGNED,
}
# Without `in`/`out`, the broker made calls, messages and meetings; buyers sign, offer, pass
# and ask questions.
OUTBOUND_BY_DEFAULT = {EventType.CALL, EventType.MESSAGE, EventType.MEETING}
DIRECTIONLESS = {EventType.NOTE}
NOT_YET = {
    "funds": "funds: arrives with buyer qualification (slice 2); kept in the note",
    "next": "next: arrives with next steps (slice 1, step 6); kept in the note",
}

KEPT = (Kind.NOTE, Kind.UNKNOWN)  # tokens whose text becomes the note

# A quoted note ("…" or “…”, closing quote optional at the end), or any run of non-spaces.
TOKEN = re.compile(r'"(?P<q1>[^"]*)"?|“(?P<q2>[^”]*)”?|(?P<word>\S+)')
AMOUNT = re.compile(r"^\$?(?P<number>\d+(?:\.\d+)?)(?P<unit>[km]?)$")


def parse(line: str) -> Parsed:
    tokens = [_classify(m) for m in TOKEN.finditer(line)]
    result = Parsed(tokens=tokens)
    for token in tokens:
        _apply(result, token)
    kept = [t.value if t.kind is Kind.NOTE else t.text for t in tokens if t.kind in KEPT]
    result.note = " ".join(text for text in kept if text) or None
    _fill_defaults(result)
    return result


def _classify(match: re.Match[str]) -> Token:
    """What one token is, judged on its own."""
    text, start, end = match.group(0), match.start(), match.end()
    if match.group("word") is None:
        quoted = match.group("q1") if match.group("q1") is not None else match.group("q2")
        return Token(text, start, end, Kind.NOTE, quoted.strip())

    word = text.lower()
    key, colon, value = word.partition(":")

    def token(kind: Kind, value: str | None = None, problem: str | None = None) -> Token:
        return Token(text, start, end, kind, value, problem)

    def unknown(problem: str) -> Token:
        return token(Kind.UNKNOWN, problem=problem)

    if word.startswith("@"):
        return token(Kind.BUYER, word[1:]) if word[1:] else unknown("@ needs a buyer name")
    if word.startswith("#"):
        return token(Kind.DEAL, word[1:]) if word[1:] else unknown("# needs a deal")
    if word in EVENT_WORDS:
        return token(Kind.TYPE, word)
    if word in ("in", "out"):
        return token(Kind.DIRECTION, word)
    if not colon:
        if word in ("offer", "pass"):
            hint = (
                "an amount, e.g. offer:250k" if word == "offer" else "a reason, e.g. pass:valuation"
            )
            return unknown(f"{word} needs {hint}")
        return unknown("not shorthand; kept in the note")

    if key in NOT_YET:
        return unknown(NOT_YET[key])
    if not value:
        return unknown(f"{key}: needs a value")
    if key == "offer":
        amount = _amount(value)
        if amount is None:
            return unknown("offer needs an amount like 250k, 1.2m or 250000")
        return token(Kind.TYPE, f"offer:{amount}")
    if key == "pass":
        reason = value.replace("-", "_")
        if reason not in PassReason:
            return unknown(f"unknown pass reason; use one of: {_choices(PassReason)}")
        return token(Kind.TYPE, f"pass:{reason}")
    if key == "via":
        if value not in Channel:
            return unknown(f"unknown channel; use one of: {_choices(Channel)}")
        return token(Kind.CHANNEL, value)
    if key == "q":
        return token(Kind.TOPIC, value.replace("-", " "))
    if key == "camp":
        return token(Kind.CAMPAIGN, value)
    return unknown("not shorthand; kept in the note")


def _apply(result: Parsed, token: Token) -> None:
    """Put a token's value into the entry; a second buyer, deal, etc. is refused."""
    if token.kind in (Kind.NOTE, Kind.UNKNOWN):
        return
    slot = {
        Kind.BUYER: "buyer",
        Kind.DEAL: "deal",
        Kind.TYPE: "type",
        Kind.DIRECTION: "direction",
        Kind.CHANNEL: "channel",
        Kind.TOPIC: "topic",
        Kind.CAMPAIGN: "campaign",
    }[token.kind]
    if getattr(result, slot) is not None:
        token.kind, token.problem = Kind.UNKNOWN, f"only one {slot} per entry; kept in the note"
        return
    value = token.value
    if token.kind is Kind.TYPE:
        word, _, extra = value.partition(":")
        if word == "offer":
            result.type, result.amount = EventType.OFFER, int(extra)
        elif word == "pass":
            result.type, result.pass_reason = EventType.PASS, PassReason(extra)
        else:
            result.type = EVENT_WORDS[word]
    elif token.kind is Kind.DIRECTION:
        result.direction = Direction.INBOUND if value == "in" else Direction.OUTBOUND
    elif token.kind is Kind.CHANNEL:
        result.channel = Channel(value)
    else:
        setattr(result, slot, value)


def _fill_defaults(result: Parsed) -> None:
    """Infer what wasn't typed (SPEC F0.3 defaults) and note what's still missing."""
    if result.type is None:
        if result.topic is not None:
            result.type = EventType.DILIGENCE_QUESTION  # "q:churn" alone: the buyer asked
        elif result.note is not None:
            result.type = EventType.NOTE  # just text: a note on the deal or buyer
        else:
            result.problems.append(
                "Say what happened: call, msg, meeting, nda, offer:<amount>, "
                "pass:<reason>, q:<topic>, or a quoted note."
            )
            return
    if result.buyer is None and result.deal is None:
        result.problems.append("Add a buyer (@name) or a deal (#deal), or both.")
    if result.type in (EventType.PASS, EventType.OFFER, EventType.NDA_SIGNED):
        if result.buyer is None or result.deal is None:
            result.problems.append(f"{EVENT_LABELS[result.type]} needs both @buyer and #deal.")
    if result.type in DIRECTIONLESS:
        if result.direction is not None or result.channel is not None:
            result.problems.append("A note has no direction or channel.")
        return
    if result.direction is None:
        result.direction = default_direction(result.type)
    if result.channel is None:
        result.channel = default_channel(result.type)


def default_direction(type_: EventType) -> Direction:
    """Who acted when it isn't said: the broker for calls, messages and meetings, else the buyer.

    Shared with the log form, so shorthand and form entries can't drift apart.
    """
    return Direction.OUTBOUND if type_ in OUTBOUND_BY_DEFAULT else Direction.INBOUND


def default_channel(type_: EventType) -> Channel:
    """How it happened when it isn't said: by phone for calls, on the platform otherwise."""
    return Channel.PHONE if type_ is EventType.CALL else Channel.PLATFORM


EVENT_LABELS = {
    EventType.PASS: "A pass",
    EventType.OFFER: "An offer",
    EventType.NDA_SIGNED: "An NDA",
}


def _amount(text: str) -> int | None:
    """250k, 1.2m, $250,000 or 250000 → whole dollars."""
    match = AMOUNT.match(text.replace(",", ""))
    if match is None:
        return None
    multiplier = {"": 1, "k": 1_000, "m": 1_000_000}[match.group("unit")]
    return round(float(match.group("number")) * multiplier)


def _choices(enum: type[StrEnum]) -> str:
    return ", ".join(e.value.replace("_", "-") for e in enum)
