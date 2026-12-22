"""Log API (SPEC F0.3): save what happened, as picked in the log form.

One endpoint, no preview: the form shows its fields as they are, so there's nothing to explain
before saving. What it can't see (a deal that's gone, a name already taken) comes back as a 422
listing every problem at once.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from dealdesk.api.brokers import CurrentBroker
from dealdesk.api.deals import PersonOut
from dealdesk.api.quicklog import SavedOut
from dealdesk.db import SessionDep
from dealdesk.models import Buyer
from dealdesk.models.events import Channel, Direction, EventType, PassReason
from dealdesk.quicklog.form import FormEntry, save_form
from dealdesk.quicklog.save import CantSave

router = APIRouter(prefix="/log", tags=["log"])


class LogIn(BaseModel):
    type: EventType
    buyer_id: int | None = None
    new_buyer: str | None = Field(default=None, max_length=100)  # buyer.display_name's size
    deal: str | None = None  # the deal's slug
    direction: Direction | None = None  # left out: the type's default
    channel: Channel | None = None  # left out: the type's default
    topic: str | None = Field(default=None, max_length=200)
    amount: int | None = Field(default=None, gt=0)
    pass_reason: PassReason | None = None
    campaign_id: int | None = None
    note: str | None = Field(default=None, max_length=2000)


@router.post("", status_code=201)
def log(body: LogIn, session: SessionDep, broker: CurrentBroker) -> SavedOut:
    """Save the entry as the acting broker, at the current sim time."""
    fields = body.model_dump()
    fields["deal_slug"] = fields.pop("deal")  # the API says "deal", like the rest of it
    entry = FormEntry(**fields)
    try:
        saved = save_form(session, entry, broker)
    except CantSave as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    session.commit()
    buyer = None
    if saved.event.buyer_id is not None:
        about = saved.new_buyer or session.get(Buyer, saved.event.buyer_id)
        buyer = PersonOut(id=about.id, name=about.display_name)
    return SavedOut(event_id=saved.event.id, buyer=buyer, created_buyer=saved.new_buyer is not None)
