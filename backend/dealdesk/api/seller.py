"""Seller side of a deal: its due-diligence checklist and hand-logged blockers (SPEC F0.8).

These rows are state, not the event log, so they change in place; each change is stamped
with the sim time. Overdue items and long-open blockers feed rule R3 (step 6b).
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from dealdesk.api.brokers import CurrentBroker
from dealdesk.api.deals import BlockerOut, ChecklistItemOut, blocker_out
from dealdesk.clock import sim_now
from dealdesk.db import SessionDep
from dealdesk.models import Broker, ChecklistItem, Deal, SellerBlocker
from dealdesk.models.seller import BlockerKind, ChecklistStatus

router = APIRouter(tags=["seller"])

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChecklistStatusIn(BaseModel):
    status: ChecklistStatus


class BlockerIn(BaseModel):
    kind: BlockerKind = BlockerKind.OTHER
    description: Annotated[Text, Field(max_length=2000)]


@router.put("/deals/{slug}/checklist/{key}")
def set_checklist_status(
    slug: str, key: str, body: ChecklistStatusIn, session: SessionDep
) -> ChecklistItemOut:
    """Move an item to any status, now (sim time).

    Forward stamps the new status's date and keeps the earlier ones. A skipped step stays
    undated: marking an item verified straight away doesn't invent a request date. Backward
    is for fixing mistakes, so it clears the dates of the statuses being undone.
    """
    item = session.scalar(
        select(ChecklistItem)
        .join(Deal, ChecklistItem.deal_id == Deal.id)
        .where(Deal.slug == slug, ChecklistItem.key == key)
    )
    if item is None:
        raise HTTPException(404, f"Deal {slug!r} has no checklist item {key!r}.")
    new = body.status
    if new is not item.status:
        if new.rank > item.status.rank:
            setattr(item, new.date_field, sim_now(session))
        for later in ChecklistStatus:
            if later.rank > new.rank and later.date_field:
                setattr(item, later.date_field, None)
        item.status = new
        session.commit()
    return ChecklistItemOut(
        key=item.key,
        label=item.label,
        status=item.status,
        requested_at=item.requested_at,
        received_at=item.received_at,
        verified_at=item.verified_at,
    )


@router.post("/deals/{slug}/blockers", status_code=201)
def log_blocker(
    slug: str, body: BlockerIn, session: SessionDep, broker: CurrentBroker
) -> BlockerOut:
    """Open a seller blocker on the deal now, logged by the acting broker."""
    deal = session.scalar(select(Deal).where(Deal.slug == slug))
    if deal is None:
        raise HTTPException(404, f"There is no deal {slug!r}.")
    blocker = SellerBlocker(
        deal_id=deal.id,
        kind=body.kind,
        description=body.description,
        opened_at=sim_now(session),
        logged_by_broker_id=broker.id,
    )
    session.add(blocker)
    session.commit()
    return blocker_out(blocker, broker)


@router.put("/blockers/{blocker_id}/resolve")
def resolve_blocker(blocker_id: int, session: SessionDep) -> BlockerOut:
    """Close a blocker now. Resolving twice is refused, so the first date stands."""
    blocker = session.get(SellerBlocker, blocker_id)
    if blocker is None:
        raise HTTPException(404, f"There is no blocker {blocker_id}.")
    if blocker.resolved_at is not None:
        raise HTTPException(409, "That blocker is already resolved.")
    blocker.resolved_at = sim_now(session)
    session.commit()
    return blocker_out(blocker, session.get_one(Broker, blocker.logged_by_broker_id))
