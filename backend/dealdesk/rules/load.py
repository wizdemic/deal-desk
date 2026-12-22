"""Read the rules' snapshot from the database (the rules themselves never touch it).

The same Snapshot that tests build by hand, or from the seed script (tests/seed_snapshot.py),
built from the rows instead. Rows dated after `now` are left out, and events count from when
they reached Dealdesk (ingested_at), not when they happened. Stages, checklist statuses and
blockers are read as they stand: in slice 1 `now` is always the clock's current time.
Corrections aren't applied yet: no code writes correction events in slice 1.
"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.models import (
    Campaign,
    ChecklistItem,
    Deal,
    DealStageChange,
    Event,
    SellerBlocker,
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
            ChecklistItem.id, ChecklistItem.deal_id, ChecklistItem.label, ChecklistItem.requested_at
        )
        .where(
            ChecklistItem.status == ChecklistStatus.REQUESTED,
            ChecklistItem.requested_at <= now,
        )
        .order_by(ChecklistItem.id)
    ).all()
    return [RequestedItem(*row) for row in rows]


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
    return [OpenBlocker(*row) for row in rows]


def _sent_touches(session: Session, now: datetime) -> list[SentTouch]:
    rows = session.execute(
        select(Touch.id, Touch.at, Campaign.deal_id, Touch.buyer_id)
        .join(Campaign, Touch.campaign_id == Campaign.id)
        .where(Touch.kind == TouchKind.SENT, Touch.at <= now)
        .order_by(Touch.id)
    ).all()
    return [SentTouch(*row) for row in rows]
