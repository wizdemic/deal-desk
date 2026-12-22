"""Importing a chat export into a deal (SPEC F0.4, F0.6): a preview first, then the import.

The preview reads the file and writes nothing. It says how many messages are new, suggests who
each sender is, and asks the date order when the file can't tell. The broker then says, per
sender: that's me, that's this buyer, a new buyer, not a buyer, or decide later.

The import stores the file once (by its hash), every new message as written, and one `message`
event per message from the broker or the buyer, on WhatsApp, inbound or outbound. Only 1:1
chats are supported: with two buyers in one chat, a reply from the broker has no single
recipient. What can't be settled now goes to the review queue: a sender to decide later,
messages dated after the sim's now, and lines that couldn't be read.

Nothing here guesses. A sender is matched only by an identity the buyer already has, and an
answer given in the preview or the review queue teaches Dealdesk that sender for next time.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from dealdesk.clock import sim_now
from dealdesk.importers.chat_export import (
    PARSER_VERSION,
    ChatMessage,
    ParsedChat,
    is_phone,
    parse_chat_export,
)
from dealdesk.models import Broker, Buyer, BuyerIdentity, Deal, Event, Message, SourceDocument
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.events import Channel, Direction, DocumentKind, EventType, SourceSystem
from dealdesk.models.review import ReviewItem, ReviewKind, ReviewStatus

IMPORTER_VERSION = "chat_import.v1"  # stored on every event; bump when these rules change

Role = Literal["you", "buyer", "new_buyer", "skip", "later"]
BUYER_ROLES = ("buyer", "new_buyer", "later")  # the chat's buyer: known, new, or not yet


class CantImport(ValueError):
    """The file or the answers can't be imported as they are. Nothing was written."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(" ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class BuyerRef:
    id: int
    name: str


@dataclass(frozen=True)
class SenderPreview:
    label: str  # as written in the file
    messages: int
    is_phone: bool
    suggested: Role | None  # "you" or "buyer" when Dealdesk recognises them, else None
    buyer: BuyerRef | None  # the recognised buyer, with "buyer"


@dataclass(frozen=True)
class PreviousImport:
    doc_id: int
    deal_slug: str | None
    uploaded_at: datetime


@dataclass
class Preview:
    filename: str
    needs_date_order: bool  # ask "day first or month first?", then preview again
    already_imported: PreviousImport | None  # the very same file: importing again does nothing
    messages: int = 0
    new_messages: int = 0  # not stored by an earlier, overlapping import
    future_messages: int = 0  # dated after the sim's now: they'll go to review
    first_at: datetime | None = None
    last_at: datetime | None = None
    senders: list[SenderPreview] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # unreadable lines: they'll go to review


@dataclass(frozen=True)
class SenderChoice:
    label: str
    role: Role
    buyer_id: int | None = None  # with "buyer"
    new_buyer_name: str | None = None  # with "new_buyer"


@dataclass
class Imported:
    doc: SourceDocument
    duplicate: bool  # the same file was imported before: nothing new was written
    messages: int = 0  # new messages stored
    events: int = 0  # events made from them
    review_items: list[ReviewItem] = field(default_factory=list)
    new_buyer: Buyer | None = None


# --- preview ----------------------------------------------------------------------------------


def preview_chat(
    session: Session,
    raw: bytes,
    filename: str,
    broker: Broker,
    *,
    day_first: bool | None = None,
) -> Preview:
    """What importing this file would do. Writes nothing."""
    chat = parse_chat_export(raw, day_first=day_first)
    preview = Preview(
        filename=filename,
        needs_date_order=chat.needs_date_order,
        already_imported=_previous(session, raw),
        problems=list(chat.problems),
    )
    if not chat.messages:
        return preview
    now = sim_now(session)
    stored = _stored_ids(session, chat.messages)
    preview.messages = len(chat.messages)
    preview.new_messages = sum(m.external_id not in stored for m in chat.messages)
    preview.future_messages = sum(m.sent_at > now for m in chat.messages)
    preview.first_at = min(m.sent_at for m in chat.messages)
    preview.last_at = max(m.sent_at for m in chat.messages)
    for sender in chat.senders:
        buyer = _match_buyer(session, sender.label)
        if _is_broker(sender.label, broker):
            suggested: Role | None = "you"
        else:
            suggested = "buyer" if buyer else None
        preview.senders.append(
            SenderPreview(sender.label, sender.messages, sender.is_phone, suggested, buyer)
        )
    return preview


# --- import -----------------------------------------------------------------------------------


def import_chat(
    session: Session,
    raw: bytes,
    filename: str,
    deal: Deal,
    broker: Broker,
    choices: list[SenderChoice],
    *,
    day_first: bool | None = None,
) -> Imported:
    """Store the file, its new messages and their events; queue what's left for review.

    Raises CantImport, having written nothing, when the file can't be read or the answers
    don't fit it. Doesn't commit.
    """
    previous = session.scalar(select(SourceDocument).where(SourceDocument.sha256 == _hash(raw)))
    if previous is not None:
        return Imported(doc=previous, duplicate=True)

    chat = parse_chat_export(raw, day_first=day_first)
    if chat.needs_date_order:
        raise CantImport(["Say whether the dates are day first or month first."])
    if not chat.messages:
        raise CantImport(chat.problems or ["No messages found: is this a chat export?"])
    roles = _check_choices(session, chat, choices)

    now = sim_now(session)
    doc = SourceDocument(
        kind=DocumentKind.CHAT,
        filename=filename[:255],
        sha256=_hash(raw),
        raw=raw,
        deal_id=deal.id,
        uploaded_by_broker_id=broker.id,
        uploaded_at=now,
    )
    session.add(doc)
    session.flush()
    result = Imported(doc=doc, duplicate=False)

    you = next((c.label for c in roles.values() if c.role == "you"), None)
    buyer_choice = next((c for c in roles.values() if c.role in BUYER_ROLES), None)
    buyer_label = buyer_choice.label if buyer_choice else None
    buyer_id: int | None = None  # known now, or later from the review queue
    if buyer_choice is not None and buyer_choice.role == "new_buyer":
        result.new_buyer = _create_buyer(session, buyer_choice, broker, now)
        buyer_id = result.new_buyer.id
    elif buyer_choice is not None and buyer_choice.buyer_id is not None:  # an existing buyer
        buyer_id = buyer_choice.buyer_id
        _learn_sender(session, buyer_id, buyer_choice.label)

    stored = _stored_ids(session, chat.messages)
    future: list[int] = []
    for m in chat.messages:
        if m.external_id in stored:
            continue  # an earlier, overlapping export brought it in already
        message = _store_message(session, doc, m)
        result.messages += 1
        if m.sent_at > now:
            future.append(message.id)
        elif buyer_id is not None and m.sender in (you, buyer_label):
            _make_event(session, message, deal, broker, buyer_id, outbound=m.sender == you, now=now)
            result.events += 1

    # Everything the review queue needs to finish the job later, without the file.
    context = {
        "you": you,
        "buyer_label": buyer_label,
        "buyer_id": buyer_id,
        "filename": doc.filename,
    }
    if buyer_choice is not None and buyer_choice.role == "later":
        sender = next(s for s in chat.senders if s.label == buyer_choice.label)
        result.review_items.append(
            _review(
                session,
                ReviewKind.UNMATCHED_SENDER,
                doc,
                deal,
                now,
                context | {"sender_label": sender.label, "is_phone": sender.is_phone},
            )
        )
    if future:
        result.review_items.append(
            _review(
                session,
                ReviewKind.FUTURE_MESSAGES,
                doc,
                deal,
                now,
                context | {"message_ids": future},
            )
        )
    if chat.problems:
        result.review_items.append(
            _review(
                session,
                ReviewKind.UNREADABLE_LINES,
                doc,
                deal,
                now,
                context | {"problems": chat.problems},
            )
        )
    session.flush()
    return result


def _check_choices(
    session: Session, chat: ParsedChat, choices: list[SenderChoice]
) -> dict[str, SenderChoice]:
    """Every sender answered once, sensibly; at most one of them the broker, one the buyer."""
    problems = []
    labels = {s.label for s in chat.senders}
    by_label: dict[str, SenderChoice] = {}
    for choice in choices:
        if choice.label not in labels:
            problems.append(f"{choice.label} doesn't write in this chat.")
        elif choice.label in by_label:
            problems.append(f"{choice.label} is answered twice.")
        else:
            by_label[choice.label] = choice
    missing = sorted(labels - by_label.keys())
    if missing:
        problems.append(f"Say who {', '.join(missing)} {'is' if len(missing) == 1 else 'are'}.")

    you = [c for c in by_label.values() if c.role == "you"]
    buyers = [c for c in by_label.values() if c.role in BUYER_ROLES]
    if len(you) > 1:
        problems.append("Only one sender can be you.")
    if len(buyers) > 1:
        problems.append(
            "Group chats aren't supported yet: only one sender can be a buyer. "
            "Mark the others as not a buyer."
        )
    for c in buyers:
        if c.role == "buyer" and (c.buyer_id is None or not _is_current_buyer(session, c.buyer_id)):
            problems.append(f"Pick which buyer {c.label} is.")
        if c.role == "new_buyer":
            name = (c.new_buyer_name or "").strip()
            if not name:
                problems.append(f"Give {c.label} a name.")
            elif len(name) > 100:
                problems.append("A buyer's name can be at most 100 characters.")
            elif _name_taken(session, name):
                problems.append(f"There's already a buyer called {name}: pick them instead.")
    if problems:
        raise CantImport(problems)
    return by_label


# --- the review queue -------------------------------------------------------------------------


def resolve_sender(
    session: Session,
    item: ReviewItem,
    broker: Broker,
    choice: SenderChoice,
) -> int:
    """Answer "who is this?" for a sender left for later. Returns how many events it made.

    `choice.role` is "buyer", "new_buyer" or "skip" (not a buyer). Raises CantImport.
    """
    _check_open(item, ReviewKind.UNMATCHED_SENDER)
    if choice.role not in ("buyer", "new_buyer", "skip"):
        raise CantImport(["Pick a buyer, create one, or mark them as not a buyer."])
    now = sim_now(session)
    context = item.payload_json
    events = 0
    buyer_id: int | None = None
    if choice.role != "skip":
        label = context["sender_label"]
        choice = SenderChoice(label, choice.role, choice.buyer_id, choice.new_buyer_name)
        if choice.role == "buyer":
            if choice.buyer_id is None or not _is_current_buyer(session, choice.buyer_id):
                raise CantImport([f"Pick which buyer {label} is."])
            buyer_id = choice.buyer_id
            _learn_sender(session, buyer_id, label)
        else:
            name = (choice.new_buyer_name or "").strip()
            if not name or len(name) > 100:
                raise CantImport([f"Give {label} a name of at most 100 characters."])
            if _name_taken(session, name):
                raise CantImport([f"There's already a buyer called {name}: pick them instead."])
            buyer_id = _create_buyer(session, choice, broker, now).id
        events = _events_for_waiting(session, item, broker, buyer_id, now, future=False)
        # A later "future messages" item for the same file can now finish too.
        for other in _open_items(session, item.doc_id, ReviewKind.FUTURE_MESSAGES):
            other.payload_json = other.payload_json | {"buyer_id": buyer_id}
    _close(item, broker, now, {"role": choice.role, "buyer_id": buyer_id})
    session.flush()
    return events


def resolve_future(session: Session, item: ReviewItem, broker: Broker, *, keep: bool) -> int:
    """Messages dated after the sim's now: import them once the clock has passed them, or
    drop them (they stay stored, with no events). Returns how many events it made."""
    _check_open(item, ReviewKind.FUTURE_MESSAGES)
    now = sim_now(session)
    events = 0
    if keep:
        if item.payload_json.get("buyer_id") is None:
            raise CantImport(["Say who the buyer in this chat is first."])
        messages = session.scalars(
            select(Message).where(Message.id.in_(item.payload_json["message_ids"]))
        ).all()
        if any(m.sent_at > now for m in messages):
            latest = max(m.sent_at for m in messages)
            raise CantImport(
                [f"These messages run to {latest:%d %b %Y}: advance the clock past that first."]
            )
        events = _events_for_waiting(
            session, item, broker, item.payload_json["buyer_id"], now, future=True
        )
    _close(item, broker, now, {"keep": keep})
    session.flush()
    return events


def dismiss(session: Session, item: ReviewItem, broker: Broker) -> None:
    """Looked at, nothing to do (e.g. unreadable lines that were only noise)."""
    _check_open(item, None)
    _close(item, broker, sim_now(session), {}, status=ReviewStatus.DISMISSED)
    session.flush()


def _events_for_waiting(
    session: Session,
    item: ReviewItem,
    broker: Broker,
    buyer_id: int,
    now: datetime,
    *,
    future: bool,
) -> int:
    """Make the events a file's held-back messages were waiting for: the broker's and the
    buyer's messages with no event yet, dated up to now (or only the listed future ones)."""
    context = item.payload_json
    senders = [label for label in (context.get("you"), context.get("buyer_label")) if label]
    query = select(Message).where(
        Message.doc_id == item.doc_id,
        Message.event_id.is_(None),
        Message.sender_label.in_(senders),
        Message.sent_at <= now,
    )
    if future:
        query = query.where(Message.id.in_(context["message_ids"]))
    else:
        # Messages that were in the future at import stay with their own review item, even if
        # the clock has passed them since: that item decides whether they're kept.
        waiting_on_clock = [
            message_id
            for other in _open_items(session, item.doc_id, ReviewKind.FUTURE_MESSAGES)
            for message_id in other.payload_json["message_ids"]
        ]
        if waiting_on_clock:
            query = query.where(Message.id.not_in(waiting_on_clock))
    deal = session.get_one(Deal, item.deal_id)
    made = 0
    for message in session.scalars(query.order_by(Message.sent_at, Message.id)):
        outbound = message.sender_label == context.get("you")
        _make_event(session, message, deal, broker, buyer_id, outbound=outbound, now=now)
        made += 1
    return made


def _review(
    session: Session,
    kind: ReviewKind,
    doc: SourceDocument,
    deal: Deal,
    now: datetime,
    payload: dict,
) -> ReviewItem:
    item = ReviewItem(
        kind=kind, doc_id=doc.id, deal_id=deal.id, payload_json=payload, created_at=now
    )
    session.add(item)
    return item


def _open_items(session: Session, doc_id: int | None, kind: ReviewKind) -> list[ReviewItem]:
    return list(
        session.scalars(
            select(ReviewItem).where(
                ReviewItem.doc_id == doc_id,
                ReviewItem.kind == kind,
                ReviewItem.status == ReviewStatus.OPEN,
            )
        )
    )


def _check_open(item: ReviewItem, kind: ReviewKind | None) -> None:
    if item.status != ReviewStatus.OPEN:
        raise CantImport(["This has already been dealt with."])
    if kind is not None and item.kind != kind:
        raise CantImport(["That answer doesn't fit this kind of item."])


def _close(
    item: ReviewItem,
    broker: Broker,
    now: datetime,
    resolution: dict,
    *,
    status: ReviewStatus = ReviewStatus.DONE,
) -> None:
    item.status = status
    item.resolved_at = now
    item.resolved_by_broker_id = broker.id
    item.resolution_json = resolution


# --- messages, events and buyers --------------------------------------------------------------


def _store_message(session: Session, doc: SourceDocument, m: ChatMessage) -> Message:
    message = Message(
        doc_id=doc.id,
        line_ref=f"line {m.line}",
        sender_label=m.sender[:255],
        sent_at=m.sent_at,
        text=m.text,
        attachment=m.attachment[:255] if m.attachment is not None else None,
        source_system=SourceSystem.CHAT_EXPORT,
        external_id=m.external_id,
    )
    session.add(message)
    session.flush()  # gives the message its id
    return message


def _make_event(
    session: Session,
    message: Message,
    deal: Deal,
    broker: Broker,
    buyer_id: int,
    *,
    outbound: bool,
    now: datetime,
) -> Event:
    """One `message` event for one chat message, at the time it was sent."""
    details: dict[str, object] = {
        "import": {
            "doc_id": message.doc_id,
            "parser_version": PARSER_VERSION,
            "importer_version": IMPORTER_VERSION,
        }
    }
    if message.attachment is not None:
        details["attachment"] = message.attachment
    event = Event(
        occurred_at=message.sent_at,
        ingested_at=now,
        broker_id=broker.id,
        deal_id=deal.id,
        buyer_id=buyer_id,
        type=EventType.MESSAGE,
        channel=Channel.WHATSAPP,
        direction=Direction.OUTBOUND if outbound else Direction.INBOUND,
        payload_json=details,
        note=message.text or None,
        source_ref=message.line_ref,
        source_system=message.source_system,
        external_id=message.external_id,
    )
    session.add(event)
    session.flush()
    message.event_id = event.id
    return event


def _create_buyer(session: Session, choice: SenderChoice, broker: Broker, now: datetime) -> Buyer:
    """A new buyer, recognised next time by their name and by this chat's sender label."""
    name = (choice.new_buyer_name or "").strip()
    buyer = Buyer(display_name=name, created_by_broker_id=broker.id, created_at=now)
    session.add(buyer)
    session.flush()  # gives the buyer its id
    session.add(
        BuyerIdentity(buyer_id=buyer.id, kind=IdentityKind.NAME, value_normalised=name.lower())
    )
    _learn_sender(session, buyer.id, choice.label)
    return buyer


def _learn_sender(session: Session, buyer_id: int, label: str) -> None:
    """Remember how this buyer shows up in chats, so the next export matches them by itself:
    a phone number by its digits, a contact name as a chat name."""
    for kind, value in _identities(label):
        exists = session.scalar(
            select(BuyerIdentity.id).where(
                BuyerIdentity.buyer_id == buyer_id,
                BuyerIdentity.kind == kind,
                BuyerIdentity.value_normalised == value,
            )
        )
        if exists is None:
            session.add(BuyerIdentity(buyer_id=buyer_id, kind=kind, value_normalised=value))


def _identities(label: str) -> list[tuple[IdentityKind, str]]:
    """How a sender label is stored as an identity: a phone number as its digits only
    ("+65 9123 4567" -> "6591234567"), anything else as a chat name, lowercased."""
    if is_phone(label):
        return [(IdentityKind.PHONE, re.sub(r"\D", "", label))]
    return [(IdentityKind.CHAT, label.strip().lower()[:254])]


def _match_buyer(session: Session, label: str) -> BuyerRef | None:
    """The one current buyer this sender is known as: by phone digits, or by a contact name
    matching their chat name or name. Two candidates would be a guess, so that's no match."""
    candidates = _identities(label)
    kind, value = candidates[0]
    if kind == IdentityKind.CHAT:
        candidates.append((IdentityKind.NAME, value))
    found = session.execute(
        select(Buyer.id, Buyer.display_name)
        .join(BuyerIdentity, BuyerIdentity.buyer_id == Buyer.id)
        .where(
            Buyer.merged_into_id.is_(None),
            or_(
                *(
                    and_(BuyerIdentity.kind == k, BuyerIdentity.value_normalised == v)
                    for k, v in candidates
                )
            ),
        )
        .distinct()
    ).all()
    if len(found) != 1:
        return None
    return BuyerRef(found[0].id, found[0].display_name)


def _is_broker(label: str, broker: Broker) -> bool:
    """The sender is the acting broker: their full name, or their first name, case aside."""
    name = broker.name.strip().lower()
    return label.strip().lower() in {name, name.split()[0] if name else name}


def _is_current_buyer(session: Session, buyer_id: int) -> bool:
    buyer = session.get(Buyer, buyer_id)
    return buyer is not None and buyer.merged_into_id is None


def _name_taken(session: Session, name: str) -> bool:
    """Whether a current buyer already goes by this name, case aside (as in the log form)."""
    return (
        session.scalar(
            select(Buyer.id)
            .join(BuyerIdentity, BuyerIdentity.buyer_id == Buyer.id)
            .where(
                Buyer.merged_into_id.is_(None),
                BuyerIdentity.kind == IdentityKind.NAME,
                BuyerIdentity.value_normalised == name.lower(),
            )
            .limit(1)
        )
        is not None
    )


def _stored_ids(session: Session, messages: list[ChatMessage]) -> set[str]:
    """Which of these messages an earlier import already stored."""
    ids = [m.external_id for m in messages]
    return set(
        session.scalars(
            select(Message.external_id).where(
                Message.source_system == SourceSystem.CHAT_EXPORT, Message.external_id.in_(ids)
            )
        )
    )


def _previous(session: Session, raw: bytes) -> PreviousImport | None:
    doc = session.scalar(select(SourceDocument).where(SourceDocument.sha256 == _hash(raw)))
    if doc is None:
        return None
    deal = session.get(Deal, doc.deal_id) if doc.deal_id else None
    return PreviousImport(doc.id, deal.slug if deal else None, doc.uploaded_at)


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()
