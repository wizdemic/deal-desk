"""Seller side of a deal: its due-diligence checklist and hand-logged blockers (SPEC F0.8).

These rows are state, not the event log, so they change in place; each change is stamped
with the sim time. Overdue items and long-open blockers feed rule R3 (step 6b).

A broker can say which buyers are waiting on a requested item or a blocker (seller requests):
the round-up then names them next to the item, and next to the buyer's own wait.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.api.brokers import CurrentBroker
from dealdesk.api.deals import BlockerOut, ChecklistItemOut, blocker_out, checklist_item_out
from dealdesk.clock import sim_now
from dealdesk.db import SessionDep
from dealdesk.models import Broker, Buyer, ChecklistItem, Deal, SellerBlocker, SellerRequest
from dealdesk.models.seller import BlockerKind, ChecklistStatus

router = APIRouter(tags=["seller"])

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChecklistStatusIn(BaseModel):
    status: ChecklistStatus


class BlockerIn(BaseModel):
    kind: BlockerKind = BlockerKind.OTHER
    description: Annotated[Text, Field(max_length=2000)]
    for_buyer_ids: list[int] = []  # buyers waiting on it


class BuyersIn(BaseModel):
    buyer_ids: Annotated[list[int], Field(min_length=1)]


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
    return checklist_item_out(session, item)


@router.post("/deals/{slug}/checklist/{key}/buyers")
def add_item_buyers(
    slug: str, key: str, body: BuyersIn, session: SessionDep, broker: CurrentBroker
) -> ChecklistItemOut:
    """Record that these buyers are waiting on a requested item. Buyers already recorded are
    left as they were, so their first request date stands."""
    item = session.scalar(
        select(ChecklistItem)
        .join(Deal, ChecklistItem.deal_id == Deal.id)
        .where(Deal.slug == slug, ChecklistItem.key == key)
    )
    if item is None:
        raise HTTPException(404, f"Deal {slug!r} has no checklist item {key!r}.")
    if item.status is not ChecklistStatus.REQUESTED:
        raise HTTPException(409, "Only a requested item has buyers waiting on it.")
    _require_buyers(session, body.buyer_ids)
    already = set(
        session.scalars(
            select(SellerRequest.buyer_id).where(SellerRequest.checklist_item_id == item.id)
        )
    )
    for buyer_id in dict.fromkeys(body.buyer_ids):  # once each, in the order given
        if buyer_id not in already:
            session.add(
                SellerRequest(
                    buyer_id=buyer_id,
                    checklist_item_id=item.id,
                    requested_at=sim_now(session),
                    logged_by_broker_id=broker.id,
                )
            )
    session.commit()
    return checklist_item_out(session, item)


@router.post("/deals/{slug}/blockers", status_code=201)
def log_blocker(
    slug: str, body: BlockerIn, session: SessionDep, broker: CurrentBroker
) -> BlockerOut:
    """Open a seller blocker on the deal now, logged by the acting broker."""
    deal = session.scalar(select(Deal).where(Deal.slug == slug))
    if deal is None:
        raise HTTPException(404, f"There is no deal {slug!r}.")
    _require_buyers(session, body.for_buyer_ids)
    now = sim_now(session)
    blocker = SellerBlocker(
        deal_id=deal.id,
        kind=body.kind,
        description=body.description,
        opened_at=now,
        logged_by_broker_id=broker.id,
    )
    session.add(blocker)
    session.flush()  # gives the blocker its id for the requests
    for buyer_id in dict.fromkeys(body.for_buyer_ids):
        session.add(
            SellerRequest(
                buyer_id=buyer_id,
                seller_blocker_id=blocker.id,
                requested_at=now,
                logged_by_broker_id=broker.id,
            )
        )
    session.commit()
    return blocker_out(session, blocker, broker)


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
    return blocker_out(session, blocker, session.get_one(Broker, blocker.logged_by_broker_id))


def _require_buyers(session: Session, ids: list[int]) -> None:
    """Every id must be a real buyer that hasn't been merged into another record."""
    found = set(
        session.scalars(select(Buyer.id).where(Buyer.id.in_(ids), Buyer.merged_into_id.is_(None)))
    )
    missing = sorted(set(ids) - found)
    if missing:
        raise HTTPException(422, f"No such buyers (or merged away): {missing}.")
