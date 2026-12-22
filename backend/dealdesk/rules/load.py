"""Read the rules' snapshot from the database (the rules themselves never touch it).

The same Snapshot that tests build by hand, or from the seed script (tests/seed_snapshot.py),
built from the rows instead. Rows dated after `now` are left out, and events count from when
they reached Dealdesk (ingested_at), not when they happened. Stages, checklist statuses and
blockers are read as they stand: in slice 1 `now` is always the clock's current time.
Corrections aren't applied yet: no code writes correction events in slice 1.
"""

from collections import defaultdict
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from dealdesk.models import (
    Buyer,
    Campaign,
    ChecklistItem,
    Deal,
    DealStageChange,
    Event,
    SellerBlocker,
    SellerRequest,
    Touch,
)
from dealdesk.models.campaign import CampaignType, TouchKind
from dealdesk.models.core import DealStage
from dealdesk.models.seller import ChecklistStatus
from dealdesk.rules.v1 import (
    DealState,
    OpenBlocker,
    RequestedItem,
    RuleEvent,
    SentTouch,
    Snapshot,
    Wanter,
)


def load_snapshot(session: Session, now: datetime) -> Snapshot:
    return Snapshot(
        now=now,
        deals=_deals(session, now),
        events=_events(session, now),
        requested_items=_requested_items(session, now),
        open_blockers=_open_blockers(session, now),
        sent_touches=_sent_touches(session, now),
    )


def _deals(session: Session, now: datetime) -> list[DealState]:
    """Every deal with its stage, and when it last became live (see DealState.live_since)."""
    went_live = dict(
        session.execute(
            select(DealStageChange.deal_id, func.max(DealStageChange.at))
            .where(DealStageChange.to_stage == DealStage.LIVE, DealStageChange.at <= now)
            .group_by(DealStageChange.deal_id)
        ).all()
    )
    first_listed = dict(
        session.execute(
            select(Campaign.deal_id, func.min(Campaign.started_at))
            .where(Campaign.type == CampaignType.LISTING_COPY, Campaign.started_at <= now)
            .group_by(Campaign.deal_id)
        ).all()
    )
    rows = session.execute(select(Deal.id, Deal.stage).order_by(Deal.id)).all()
    return [DealState(id, stage, went_live.get(id) or first_listed.get(id)) for id, stage in rows]


def _events(session: Session, now: datetime) -> list[RuleEvent]:
    rows = session.execute(
        select(
            Event.id,
            Event.occurred_at,
            Event.deal_id,
            Event.buyer_id,
            Event.broker_id,
            Event.type,
            Event.direction,
            Event.pass_reason,
            Event.note,
            Event.payload_json["topic"].astext,
        )
        .where(Event.deal_id.is_not(None), Event.ingested_at <= now)
        .order_by(Event.occurred_at, Event.id)
    ).all()
    return [RuleEvent(*row) for row in rows]


def _requested_items(session: Session, now: datetime) -> list[RequestedItem]:
    rows = session.execute(
        select(
            ChecklistItem.id,
            ChecklistItem.deal_id,
            ChecklistItem.label,
            ChecklistItem.requested_at,
        )
        .where(
            ChecklistItem.status == ChecklistStatus.REQUESTED,
            ChecklistItem.requested_at <= now,
        )
        .order_by(ChecklistItem.id)
    ).all()
    wanted = _wanted_by(session, SellerRequest.checklist_item_id, now)
    return [RequestedItem(*row, wanted_by=wanted.get(row[0], ())) for row in rows]


def _open_blockers(session: Session, now: datetime) -> list[OpenBlocker]:
    rows = session.execute(
        select(
            SellerBlocker.id,
            SellerBlocker.deal_id,
            SellerBlocker.description,
            SellerBlocker.opened_at,
        )
        .where(SellerBlocker.resolved_at.is_(None), SellerBlocker.opened_at <= now)
        .order_by(SellerBlocker.id)
    ).all()
    wanted = _wanted_by(session, SellerRequest.seller_blocker_id, now)
    return [OpenBlocker(*row, wanted_by=wanted.get(row[0], ())) for row in rows]


def _wanted_by(
    session: Session, target: InstrumentedAttribute[int | None], now: datetime
) -> dict[int, tuple[Wanter, ...]]:
    """Checklist item or blocker id -> the buyers waiting on it, by buyer id."""
    rows = session.execute(
        select(target, Buyer.id, Buyer.display_name)
        .join(Buyer, SellerRequest.buyer_id == Buyer.id)
        .where(target.is_not(None), SellerRequest.requested_at <= now)
        .order_by(Buyer.id)
    ).all()
    wanted: dict[int, list[Wanter]] = defaultdict(list)
    for target_id, buyer_id, name in rows:
        wanted[target_id].append(Wanter(buyer_id, name))
    return {k: tuple(v) for k, v in wanted.items()}


def _sent_touches(session: Session, now: datetime) -> list[SentTouch]:
    rows = session.execute(
        select(Touch.id, Touch.at, Campaign.deal_id, Touch.buyer_id)
        .join(Campaign, Touch.campaign_id == Campaign.id)
        .where(Touch.kind == TouchKind.SENT, Touch.at <= now)
        .order_by(Touch.id)
    ).all()
    return [SentTouch(*row) for row in rows]
