"""Quick-log API (SPEC F0.3): preview an entry as it's typed, then save it.

Both endpoints run the same parse and resolve, so what the preview shows is what gets saved.
The browser never parses shorthand itself: the server is the source of truth (SPEC §8).
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from dealdesk.api.brokers import CurrentBroker
from dealdesk.api.deals import PersonOut
from dealdesk.db import SessionDep
from dealdesk.models.events import Channel, Direction, EventType, PassReason
from dealdesk.quicklog.parser import Kind, parse
from dealdesk.quicklog.resolve import Match, Resolved, Status, resolve
from dealdesk.quicklog.save import CantSave, save_entry

router = APIRouter(prefix="/quicklog", tags=["quick-log"])


class TextIn(BaseModel):
    text: str = Field(max_length=2000)


class SaveIn(TextIn):
    create_buyer: bool = False  # confirms creating a buyer the entry doesn't match


class TokenOut(BaseModel):
    text: str
    start: int
    end: int
    kind: Kind
    value: str | None
    problem: str | None


class CandidateOut(BaseModel):
    id: int
    label: str
    handle: str  # type @handle / #handle to pick it


class MatchOut(BaseModel):
    typed: str
    status: Status
    id: int | None
    label: str | None
    candidates: list[CandidateOut]


class EntryOut(BaseModel):
    type: EventType | None
    direction: Direction | None
    channel: Channel | None
    topic: str | None
    amount: int | None
    pass_reason: PassReason | None
    note: str | None


class PreviewOut(BaseModel):
    tokens: list[TokenOut]
    buyer: MatchOut | None
    deal: MatchOut | None
    campaign: MatchOut | None
    entry: EntryOut
    problems: list[str]  # what stops saving
    creates_buyer: bool  # saving needs create_buyer=true
    ok: bool


class SavedOut(BaseModel):
    event_id: int
    buyer: PersonOut | None  # who the entry was about, if anyone
    created_buyer: bool


@router.post("/preview")
def preview(body: TextIn, session: SessionDep) -> PreviewOut:
    """What the text means, matched against the database. Writes nothing."""
    return _preview(resolve(session, parse(body.text)))


@router.post("", status_code=201)
def save(body: SaveIn, session: SessionDep, broker: CurrentBroker) -> SavedOut:
    """Save the entry as the acting broker, at the current sim time."""
    resolved = resolve(session, parse(body.text))
    try:
        saved = save_entry(session, resolved, body.text, broker, create_buyer=body.create_buyer)
    except CantSave as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    session.commit()
    buyer = None
    if saved.new_buyer is not None:
        buyer = PersonOut(id=saved.new_buyer.id, name=saved.new_buyer.display_name)
    elif resolved.buyer is not None:
        buyer = PersonOut(id=resolved.buyer.id, name=resolved.buyer.label)
    return SavedOut(event_id=saved.event.id, buyer=buyer, created_buyer=saved.new_buyer is not None)


def _preview(resolved: Resolved) -> PreviewOut:
    parsed = resolved.parsed
    return PreviewOut(
        tokens=[TokenOut(**vars(t)) for t in parsed.tokens],
        buyer=_match(resolved.buyer),
        deal=_match(resolved.deal),
        campaign=_match(resolved.campaign),
        entry=EntryOut(
            type=parsed.type,
            direction=parsed.direction,
            channel=parsed.channel,
            topic=parsed.topic,
            amount=parsed.amount,
            pass_reason=parsed.pass_reason,
            note=parsed.note,
        ),
        problems=parsed.problems + resolved.problems,
        creates_buyer=resolved.creates_buyer,
        ok=resolved.ok,
    )


def _match(match: Match | None) -> MatchOut | None:
    if match is None:
        return None
    return MatchOut(
        typed=match.typed,
        status=match.status,
        id=match.id,
        label=match.label,
        candidates=[CandidateOut(**vars(c)) for c in match.candidates],
    )
