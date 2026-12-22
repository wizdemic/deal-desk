"""Deals API: the deals list and one deal's page (slice 1, step 3).

Visibility is firm-wide (SPEC F0.1): the list shows the acting broker's deals by default and
everyone's with `?scope=firm`; any deal's page can be opened by anyone. Events only exist
once the sim clock has released them, so these pages change as the clock advances.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session, aliased

from dealdesk.api.brokers import CurrentBroker
from dealdesk.clock import week_of
from dealdesk.db import SessionDep
from dealdesk.models import (
    Broker,
    Buyer,
    Campaign,
    ChecklistItem,
    Deal,
    DealStageChange,
    Event,
    SellerBlocker,
    SellerRequest,
)
from dealdesk.models.campaign import CampaignType
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import EventType
from dealdesk.models.seller import BlockerKind, ChecklistStatus

router = APIRouter(prefix="/deals", tags=["deals"])

RECENT_EVENTS = 25


class PersonOut(BaseModel):
    id: int
    name: str


class DealRowOut(BaseModel):
    id: int
    slug: str
    name: str
    business_model: BusinessModel
    stage: DealStage
    asking_price: int | None
    owner: PersonOut
    ndas: int
    offers: int
    passes: int
    last_activity_at: datetime | None  # when the latest event on the deal happened


class ChecklistItemOut(BaseModel):
    key: str
    label: str
    status: ChecklistStatus
    requested_at: datetime | None
    received_at: datetime | None
    verified_at: datetime | None
    wanted_by: list[PersonOut]  # buyers waiting on it, by name


class ChecklistOut(BaseModel):
    total: int
    received: int  # received or verified
    verified: int
    items: list[ChecklistItemOut]


class BlockerOut(BaseModel):
    id: int
    kind: BlockerKind
    description: str
    opened_at: datetime
    resolved_at: datetime | None  # None while open
    logged_by: PersonOut
    wanted_by: list[PersonOut]  # buyers waiting on it, by name


class ListingCopyOut(BaseModel):
    name: str
    headline: str | None
    hypothesis: str
    started_at: datetime
    ended_at: datetime | None  # None while it's the live version


class StageChangeOut(BaseModel):
    from_stage: DealStage | None
    to_stage: DealStage
    at: datetime
    by: PersonOut


class EventOut(BaseModel):
    id: int
    occurred_at: datetime
    week: int  # sim week it happened in; 0 means before the simulation started
    late: bool  # arrived after the week it happened in had ended
    type: EventType
    channel: str | None
    direction: str | None
    buyer: PersonOut | None
    logged_by: PersonOut
    note: str | None
    pass_reason: str | None
    details: dict


class DealOut(BaseModel):
    id: int
    slug: str
    name: str
    niche: str | None
    business_model: BusinessModel
    stage: DealStage
    asking_price: int | None
    ttm_revenue: int | None
    ttm_profit: int | None
    owner: PersonOut
    checklist: ChecklistOut
    blockers: list[BlockerOut]  # open ones first (oldest first), then resolved (newest first)
    listing_copies: list[ListingCopyOut]
    stage_history: list[StageChangeOut]
    recent_events: list[EventOut]


@router.get("")
def list_deals(
    session: SessionDep,
    broker: CurrentBroker,
    scope: Annotated[Literal["mine", "firm"], Query()] = "mine",
) -> list[DealRowOut]:
    """The acting broker's deals, or the whole firm's, by name, with activity so far."""
    query = select(Deal, Broker).join(Broker, Deal.owner_broker_id == Broker.id)
    if scope == "mine":
        query = query.where(Deal.owner_broker_id == broker.id)
    rows = session.execute(query.order_by(Deal.name)).all()
    counts = _activity(session, [deal.id for deal, _ in rows])
    return [
        DealRowOut(
            id=deal.id,
            slug=deal.slug,
            name=deal.name,
            business_model=deal.business_model,
            stage=deal.stage,
            asking_price=_dollars(deal.asking_price),
            owner=PersonOut(id=owner.id, name=owner.name),
            **counts.get(deal.id, _NO_ACTIVITY),
        )
        for deal, owner in rows
    ]


@router.get("/{slug}")
def read_deal(slug: str, session: SessionDep) -> DealOut:
    """One deal: numbers, checklist, listing copy versions, stage history, latest events."""
    deal = session.scalar(select(Deal).where(Deal.slug == slug))
    if deal is None:
        raise HTTPException(status_code=404, detail=f"There is no deal {slug!r}.")
    return DealOut(
        id=deal.id,
        slug=deal.slug,
        name=deal.name,
        niche=deal.profile_json.get("niche"),
        business_model=deal.business_model,
        stage=deal.stage,
        asking_price=_dollars(deal.asking_price),
        ttm_revenue=_dollars(deal.ttm_revenue),
        ttm_profit=_dollars(deal.ttm_profit),
        owner=PersonOut(id=deal.owner.id, name=deal.owner.name),
        checklist=_checklist(session, deal.id),
        blockers=_blockers(session, deal.id),
        listing_copies=_listing_copies(session, deal.id),
        stage_history=_stage_history(session, deal.id),
        recent_events=_recent_events(session, deal.id),
    )


# --- pieces of the responses -----------------------------------------------------------------

_NO_ACTIVITY = {"ndas": 0, "offers": 0, "passes": 0, "last_activity_at": None}


def _activity(session: Session, deal_ids: list[int]) -> dict[int, dict]:
    """Per deal: NDAs, offers and passes so far, and when the latest event happened."""
    rows = session.execute(
        select(
            Event.deal_id,
            func.count().filter(Event.type == EventType.NDA_SIGNED),
            func.count().filter(Event.type == EventType.OFFER),
            func.count().filter(Event.type == EventType.PASS),
            func.max(Event.occurred_at),
        )
        .where(Event.deal_id.in_(deal_ids))
        .group_by(Event.deal_id)
    ).all()
    return {
        deal_id: {"ndas": ndas, "offers": offers, "passes": passes, "last_activity_at": last}
        for deal_id, ndas, offers, passes, last in rows
    }


def _checklist(session: Session, deal_id: int) -> ChecklistOut:
    items = session.scalars(
        select(ChecklistItem).where(ChecklistItem.deal_id == deal_id).order_by(ChecklistItem.id)
    ).all()
    done = (ChecklistStatus.RECEIVED, ChecklistStatus.VERIFIED)
    return ChecklistOut(
        total=len(items),
        received=sum(i.status in done for i in items),
        verified=sum(i.status is ChecklistStatus.VERIFIED for i in items),
        items=[checklist_item_out(session, i) for i in items],
    )


def checklist_item_out(session: Session, item: ChecklistItem) -> ChecklistItemOut:
    return ChecklistItemOut(
        key=item.key,
        label=item.label,
        status=item.status,
        requested_at=item.requested_at,
        received_at=item.received_at,
        verified_at=item.verified_at,
        wanted_by=wanted_by(session, SellerRequest.checklist_item_id == item.id),
    )


def wanted_by(session: Session, which: ColumnElement[bool]) -> list[PersonOut]:
    """The buyers waiting on one checklist item or blocker, by name."""
    rows = session.execute(
        select(Buyer.id, Buyer.display_name)
        .join(SellerRequest, SellerRequest.buyer_id == Buyer.id)
        .where(which)
        .order_by(Buyer.display_name, Buyer.id)
    ).all()
    return [PersonOut(id=id, name=name) for id, name in rows]


def _blockers(session: Session, deal_id: int) -> list[BlockerOut]:
    rows = session.execute(
        select(SellerBlocker, Broker)
        .join(Broker, SellerBlocker.logged_by_broker_id == Broker.id)
        .where(SellerBlocker.deal_id == deal_id)
    ).all()
    still_open = sorted((r for r in rows if r[0].resolved_at is None), key=lambda r: r[0].opened_at)
    resolved = sorted(
        (r for r in rows if r[0].resolved_at is not None),
        key=lambda r: r[0].resolved_at,
        reverse=True,
    )
    return [blocker_out(session, blocker, by) for blocker, by in [*still_open, *resolved]]


def blocker_out(session: Session, blocker: SellerBlocker, logged_by: Broker) -> BlockerOut:
    return BlockerOut(
        id=blocker.id,
        kind=blocker.kind,
        description=blocker.description,
        opened_at=blocker.opened_at,
        resolved_at=blocker.resolved_at,
        logged_by=PersonOut(id=logged_by.id, name=logged_by.name),
        wanted_by=wanted_by(session, SellerRequest.seller_blocker_id == blocker.id),
    )


def _listing_copies(session: Session, deal_id: int) -> list[ListingCopyOut]:
    campaigns = session.scalars(
        select(Campaign)
        .where(Campaign.deal_id == deal_id, Campaign.type == CampaignType.LISTING_COPY)
        .order_by(Campaign.started_at, Campaign.id)
    ).all()
    return [
        ListingCopyOut(
            name=c.name,
            headline=(c.copy_json or {}).get("headline"),
            hypothesis=c.hypothesis,
            started_at=c.started_at,
            ended_at=c.ended_at,
        )
        for c in campaigns
    ]


def _stage_history(session: Session, deal_id: int) -> list[StageChangeOut]:
    rows = session.execute(
        select(DealStageChange, Broker)
        .join(Broker, DealStageChange.by_broker_id == Broker.id)
        .where(DealStageChange.deal_id == deal_id)
        .order_by(DealStageChange.at, DealStageChange.id)
    ).all()
    return [
        StageChangeOut(
            from_stage=change.from_stage,
            to_stage=change.to_stage,
            at=change.at,
            by=PersonOut(id=by.id, name=by.name),
        )
        for change, by in rows
    ]


def _recent_events(session: Session, deal_id: int) -> list[EventOut]:
    """The latest events on the deal, newest first, with who logged them and which buyer."""
    logger = aliased(Broker)
    rows = session.execute(
        select(Event, logger, Buyer)
        .join(logger, Event.broker_id == logger.id)
        .outerjoin(Buyer, Event.buyer_id == Buyer.id)
        .where(Event.deal_id == deal_id)
        .order_by(Event.occurred_at.desc(), Event.id.desc())
        .limit(RECENT_EVENTS)
    ).all()
    return [
        EventOut(
            id=e.id,
            occurred_at=e.occurred_at,
            week=week_of(e.occurred_at),
            late=week_of(e.ingested_at) > week_of(e.occurred_at),
            type=e.type,
            channel=e.channel,
            direction=e.direction,
            buyer=PersonOut(id=buyer.id, name=buyer.display_name) if buyer else None,
            logged_by=PersonOut(id=by.id, name=by.name),
            note=e.note,
            pass_reason=e.pass_reason,
            details=e.payload_json,
        )
        for e, by, buyer in rows
    ]


def _dollars(amount: Decimal | None) -> int | None:
    """Money as whole dollars: JSON numbers, not the strings Decimal would become."""
    return None if amount is None else int(amount)
