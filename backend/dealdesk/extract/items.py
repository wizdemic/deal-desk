"""What every extractor reads and what it proposes (SPEC F0.5, §8).

An extractor reads messages and proposes items: "a diligence question about churn", "an offer
of $230,000", "the broker promised the P&L by Friday". It never writes anything; the broker
decides what to accept. Everything after extraction (the review queue, accepting, the rules)
works the same whichever extractor proposed the item: the rules today, perhaps an LLM later
(ADR-001).

Every item quotes the exact text it came from, and the quote check holds every extractor to it:
an item whose quote isn't word for word in its message goes to review instead. That makes each
proposal checkable by a glance at the message, and stops an extractor inventing facts.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

Role = Literal["broker", "buyer", "seller", "other"]


class ItemKind(StrEnum):
    """What an item says. Each becomes an event, a fact or a step when accepted (later)."""

    DILIGENCE_QUESTION = "diligence_question"  # event
    CALL_REQUESTED = "call_requested"  # event
    OFFER = "offer"  # event
    PASS = "pass"  # event
    BROKER_PROMISE = "broker_promise"  # event: open_ask_on_broker (R1, R9)
    BUYER_PROMISE = "buyer_promise"  # event (R10)
    FUNDS = "funds"  # fact, claimed
    PAST_ACQUISITION = "past_acquisition"  # fact, claimed
    REPLY_CHANNEL_REQUEST = "reply_channel_request"  # proposed reply channel (F0.11)
    DOCUMENT = "document"  # an attachment matching a checklist item


@dataclass(frozen=True)
class InputMessage:
    """One message as an extractor reads it: who sent it, when, and what it said.

    Importers turn their own messages into these, and so do the golden files, so extractors
    and their evaluation never need the database.
    """

    line_ref: str  # where it is in its source: "line 12", "message 3", "04:31"
    role: Role  # who sent it, as the import settled it
    sent_at: datetime
    text: str
    attachment: str | None = None  # a file name, "" for media left out of the export


@dataclass(frozen=True)
class ChecklistRef:
    key: str
    label: str
    aliases: tuple[str, ...] = ()  # other names for it: "P&L", "profit and loss"


@dataclass(frozen=True)
class DealContext:
    """What an extractor may know about the deal: only what it needs to read messages."""

    checklist: tuple[ChecklistRef, ...] = field(default=())


class ProposedItem(BaseModel):
    """One thing an extractor found, with the exact text that triggered it."""

    model_config = ConfigDict(frozen=True)

    kind: ItemKind
    payload: dict  # what the kind needs: {"topic": "churn"}, {"amount": 230000}
    matched_text: str  # must appear word for word in the message (the quote check)
    line_ref: str  # the message it came from
    extractor: str  # name and version, e.g. "rules_extractor.v2"
    needs_review: bool = False  # unsure, or failed the quote check: the broker decides


class Extractor(Protocol):
    name: str  # "rules" | "llm"
    version: str  # e.g. "rules_extractor.v2"

    def extract(self, messages: list[InputMessage], ctx: DealContext) -> list[ProposedItem]: ...


def quote_check(items: list[ProposedItem], messages: list[InputMessage]) -> list[ProposedItem]:
    """Send to review every item whose quote isn't in its message (text or attachment name).

    Whitespace and letter case aside, so a line wrapped differently still counts as a quote.
    An item pointing at a message that doesn't exist fails too.
    """
    by_ref = {m.line_ref: m for m in messages}
    checked = []
    for item in items:
        message = by_ref.get(item.line_ref)
        source = f"{message.text}\n{message.attachment or ''}" if message else ""
        if not item.matched_text.strip() or _squash(item.matched_text) not in _squash(source):
            item = item.model_copy(update={"needs_review": True})
        checked.append(item)
    return checked


def _squash(text: str) -> str:
    return " ".join(text.split()).casefold()
