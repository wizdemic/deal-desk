"""Imports API (SPEC F0.4): bring a WhatsApp chat export into a deal, previewing it first.

The file travels as base64 inside JSON rather than as a form upload: exports are small text
files (2 MB at most), and this keeps every endpoint JSON, with no extra dependency for
multipart forms. Both endpoints send the same file; the preview writes nothing, so the import
reads it again rather than trusting what the browser kept.

Problems with the file or the answers come back as a 422 listing every problem at once, as in
the log API.
"""

import base64
import binascii
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from dealdesk.api.brokers import CurrentBroker
from dealdesk.api.deals import PersonOut
from dealdesk.db import SessionDep
from dealdesk.importers.chat_export import MAX_BYTES
from dealdesk.importers.pipeline import (
    CantImport,
    Role,
    SenderChoice,
    import_chat,
    preview_chat,
)
from dealdesk.models import Deal
from dealdesk.models.review import ReviewKind

router = APIRouter(prefix="/imports", tags=["imports"])

# base64 turns every 3 bytes into 4 characters: the largest file the parser accepts, encoded.
MAX_BASE64 = -(-MAX_BYTES // 3) * 4


class ChatFileIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_base64: Annotated[str, Field(max_length=MAX_BASE64)]
    day_first: bool | None = None  # only once the preview has asked


class SenderIn(BaseModel):
    label: str
    role: Role
    buyer_id: int | None = None  # with "buyer"
    new_buyer_name: str | None = Field(default=None, max_length=100)  # with "new_buyer"


class ChatImportIn(ChatFileIn):
    deal: str  # the deal's slug
    senders: list[SenderIn]


class SenderOut(BaseModel):
    label: str
    messages: int
    is_phone: bool
    suggested: Role | None  # "you" or "buyer" when Dealdesk recognises them
    buyer: PersonOut | None  # the recognised buyer, with "buyer"


class PreviousImportOut(BaseModel):
    deal: str | None  # the slug of the deal it went into
    uploaded_at: datetime


class ChatPreviewOut(BaseModel):
    filename: str
    needs_date_order: bool
    already_imported: PreviousImportOut | None
    messages: int
    new_messages: int
    future_messages: int
    first_at: datetime | None
    last_at: datetime | None
    senders: list[SenderOut]
    problems: list[str]


class ChatImportedOut(BaseModel):
    duplicate: bool
    messages: int
    events: int
    review: list[ReviewKind]  # what went to the review queue
    new_buyer: PersonOut | None


@router.post("/chat/preview")
def preview(body: ChatFileIn, session: SessionDep, broker: CurrentBroker) -> ChatPreviewOut:
    """What importing this file would do: messages, senders and who they might be."""
    p = preview_chat(
        session, _decode(body.content_base64), body.filename, broker, day_first=body.day_first
    )
    previous = p.already_imported
    return ChatPreviewOut(
        filename=p.filename,
        needs_date_order=p.needs_date_order,
        already_imported=(
            PreviousImportOut(deal=previous.deal_slug, uploaded_at=previous.uploaded_at)
            if previous
            else None
        ),
        messages=p.messages,
        new_messages=p.new_messages,
        future_messages=p.future_messages,
        first_at=p.first_at,
        last_at=p.last_at,
        senders=[
            SenderOut(
                label=s.label,
                messages=s.messages,
                is_phone=s.is_phone,
                suggested=s.suggested,
                buyer=PersonOut(id=s.buyer.id, name=s.buyer.name) if s.buyer else None,
            )
            for s in p.senders
        ],
        problems=p.problems,
    )


@router.post("/chat", status_code=201)
def import_(body: ChatImportIn, session: SessionDep, broker: CurrentBroker) -> ChatImportedOut:
    """Import the file into the deal with the broker's answers about each sender."""
    deal = session.scalar(select(Deal).where(Deal.slug == body.deal))
    if deal is None:
        raise HTTPException(status_code=404, detail=f"There is no deal {body.deal!r}.")
    choices = [SenderChoice(s.label, s.role, s.buyer_id, s.new_buyer_name) for s in body.senders]
    try:
        result = import_chat(
            session,
            _decode(body.content_base64),
            body.filename,
            deal,
            broker,
            choices,
            day_first=body.day_first,
        )
    except CantImport as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    session.commit()
    new = result.new_buyer
    return ChatImportedOut(
        duplicate=result.duplicate,
        messages=result.messages,
        events=result.events,
        review=[item.kind for item in result.review_items],
        new_buyer=PersonOut(id=new.id, name=new.display_name) if new else None,
    )


def _decode(content: str) -> bytes:
    try:
        return base64.b64decode(content, validate=True)
    except binascii.Error as exc:
        raise HTTPException(status_code=422, detail="The file didn't arrive intact.") from exc
