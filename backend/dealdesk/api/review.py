"""Review queue API (SPEC F0.6): what an import couldn't settle, and the broker's answers.

Each kind of item has its own answer, so each has its own endpoint: who a sender is, whether to
keep messages dated after the sim's now, or a plain dismiss. Answering a closed item, or giving
an item the wrong kind of answer, is a 409, as with next steps; an answer that doesn't fit
(a merged buyer, a name already taken) is a 422.

Like the rest of Dealdesk, the queue is visible firm-wide: it shows the acting broker's deals
by default and everyone's with `?scope=firm`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from dealdesk.api.brokers import CurrentBroker
from dealdesk.api.steps import BuyerRef, DealRef
from dealdesk.db import SessionDep
from dealdesk.importers.pipeline import (
    CantImport,
    SenderChoice,
    dismiss,
    resolve_future,
    resolve_sender,
)
from dealdesk.models import Buyer, Deal, Message, ReviewItem
from dealdesk.models.review import ReviewKind, ReviewStatus

router = APIRouter(prefix="/review", tags=["review"])

SAMPLE = 5  # messages shown with an item, enough to tell who someone is


class MessageOut(BaseModel):
    sender: str
    sent_at: datetime
    text: str
    attachment: str | None


class ReviewItemOut(BaseModel):
    id: int
    kind: ReviewKind
    deal: DealRef
    filename: str
    created_at: datetime
    sender_label: str | None  # unmatched_sender: who to identify
    is_phone: bool | None  # unmatched_sender: a number, not a saved contact
    buyer: BuyerRef | None  # future_messages: the chat's buyer, once known
    messages: int  # the messages the item is about
    latest_at: datetime | None  # future_messages: the clock must pass this to keep them
    sample: list[MessageOut]  # the first few of them
    problems: list[str]  # unreadable_lines


class CountOut(BaseModel):
    open: int


class SenderIn(BaseModel):
    role: Literal["buyer", "new_buyer", "skip"]
    buyer_id: int | None = None  # with "buyer"
    new_buyer_name: str | None = Field(default=None, max_length=100)  # with "new_buyer"


class FutureIn(BaseModel):
    keep: bool  # false: drop them (they stay stored, with no events)


class ResolvedOut(BaseModel):
    events: int  # events the answer made


@router.get("")
def list_review(
    session: SessionDep,
    broker: CurrentBroker,
    scope: Annotated[Literal["mine", "firm"], Query()] = "mine",
    deal: Annotated[str | None, Query(description="One deal's items, whoever owns it.")] = None,
) -> list[ReviewItemOut]:
    """Open items on the acting broker's deals (or the firm's, or one deal's), oldest first."""
    query = _open(broker.id, scope, deal).add_columns(Deal)
    rows = session.execute(query.order_by(ReviewItem.created_at, ReviewItem.id)).all()
    return [_out(session, item, deal) for item, deal in rows]


@router.get("/count")
def count_review(
    session: SessionDep,
    broker: CurrentBroker,
    scope: Annotated[Literal["mine", "firm"], Query()] = "mine",
) -> CountOut:
    """How many items are open: the number beside "Review" in the header."""
    query = _open(broker.id, scope, None).with_only_columns(func.count(ReviewItem.id))
    return CountOut(open=session.scalar(query) or 0)


@router.post("/{item_id}/sender")
def answer_sender(
    item_id: int, body: SenderIn, session: SessionDep, broker: CurrentBroker
) -> ResolvedOut:
    """Say who a sender left for later is: a buyer, a new buyer, or not a buyer."""
    item = _get_open(session, item_id, ReviewKind.UNMATCHED_SENDER)
    choice = SenderChoice("", body.role, body.buyer_id, body.new_buyer_name)
    with _answering():
        events = resolve_sender(session, item, broker, choice)
    session.commit()
    return ResolvedOut(events=events)


@router.post("/{item_id}/future")
def answer_future(
    item_id: int, body: FutureIn, session: SessionDep, broker: CurrentBroker
) -> ResolvedOut:
    """Keep messages dated after the sim's now (once the clock has passed them), or drop them."""
    item = _get_open(session, item_id, ReviewKind.FUTURE_MESSAGES)
    with _answering():
        events = resolve_future(session, item, broker, keep=body.keep)
    session.commit()
    return ResolvedOut(events=events)


@router.post("/{item_id}/dismiss")
def dismiss_item(item_id: int, session: SessionDep, broker: CurrentBroker) -> ResolvedOut:
    """Close an item with nothing to do, e.g. unreadable lines that were only noise."""
    item = _get_open(session, item_id, None)
    dismiss(session, item, broker)
    session.commit()
    return ResolvedOut(events=0)


def _open(broker_id: int, scope: str, deal: str | None) -> Select:
    query = (
        select(ReviewItem)
        .join(Deal, ReviewItem.deal_id == Deal.id)
        .where(ReviewItem.status == ReviewStatus.OPEN)
    )
    if deal is not None:
        return query.where(Deal.slug == deal)
    if scope == "mine":
        return query.where(Deal.owner_broker_id == broker_id)
    return query


def _get_open(session: Session, item_id: int, kind: ReviewKind | None) -> ReviewItem:
    item = session.get(ReviewItem, item_id)
    if item is None:
        raise HTTPException(404, f"There is no review item {item_id}.")
    if item.status != ReviewStatus.OPEN:
        raise HTTPException(409, f"This item is already {item.status.value}.")
    if kind is not None and item.kind != kind:
        raise HTTPException(409, f"This item is about {item.kind.value}, not {kind.value}.")
    return item


@contextmanager
def _answering() -> Iterator[None]:
    """An answer that doesn't fit is a 422, with the service's own words."""
    try:
        yield
    except CantImport as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _out(session: Session, item: ReviewItem, deal: Deal) -> ReviewItemOut:
    payload = item.payload_json
    messages = select(Message).where(Message.doc_id == item.doc_id)
    if item.kind == ReviewKind.UNMATCHED_SENDER:
        messages = messages.where(Message.sender_label == payload["sender_label"])
    elif item.kind == ReviewKind.FUTURE_MESSAGES:
        messages = messages.where(Message.id.in_(payload["message_ids"]))
    else:
        messages = None  # unreadable lines: the problems say it all

    count, latest, sample = 0, None, []
    if messages is not None:
        count, latest = session.execute(
            messages.with_only_columns(func.count(Message.id), func.max(Message.sent_at))
        ).one()
        sample = [
            MessageOut(
                sender=m.sender_label, sent_at=m.sent_at, text=m.text, attachment=m.attachment
            )
            for m in session.scalars(messages.order_by(Message.sent_at, Message.id).limit(SAMPLE))
        ]

    buyer = None
    if item.kind == ReviewKind.FUTURE_MESSAGES and payload.get("buyer_id") is not None:
        found = session.get(Buyer, payload["buyer_id"])
        buyer = BuyerRef(id=found.id, name=found.display_name) if found else None

    return ReviewItemOut(
        id=item.id,
        kind=item.kind,
        deal=DealRef(slug=deal.slug, name=deal.name),
        filename=payload.get("filename", ""),
        created_at=item.created_at,
        sender_label=payload.get("sender_label"),
        is_phone=payload.get("is_phone"),
        buyer=buyer,
        messages=count,
        latest_at=latest if item.kind == ReviewKind.FUTURE_MESSAGES else None,
        sample=sample,
        problems=payload.get("problems", []) if item.kind == ReviewKind.UNREADABLE_LINES else [],
    )
