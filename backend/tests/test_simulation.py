"""Advancing the simulation releases scripted changes when, and only when, they are due."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.clock import SIM_START, week_start
from dealdesk.models import (
    Broker,
    Buyer,
    Campaign,
    ChecklistItem,
    Deal,
    DealStageChange,
    Event,
    SellerRequest,
    SimTimelineItem,
)
from dealdesk.models.campaign import CampaignType, ExpectedDirection, FunnelMetric
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.seller import ChecklistStatus
from dealdesk.models.simulation import TimelineKind
from dealdesk.simulation import TimelineError, advance_week

MON_WEEK_1 = week_start(1) + timedelta(hours=9)  # Monday 09:00 of sim week 1
MON_WEEK_2 = week_start(2) + timedelta(hours=9)


# --- helpers -------------------------------------------------------------------------------


def add_world(db: Session) -> tuple[Broker, Deal]:
    broker = Broker(name="Alex Tan", email="alex@example.test", password_hash="x")
    db.add(broker)
    db.flush()
    deal = Deal(
        owner_broker_id=broker.id,
        name="Acme SaaS",
        slug="acme-saas",
        business_model=BusinessModel.SAAS,
        stage=DealStage.LIVE,
    )
    db.add(deal)
    db.flush()
    return broker, deal


def schedule(db: Session, release_at: datetime, kind: TimelineKind, **payload: object) -> None:
    db.add(SimTimelineItem(release_at=release_at, kind=kind, payload_json=payload))
    db.flush()


def note(broker: Broker, deal: Deal, occurred_at: datetime) -> dict[str, object]:
    return {
        "broker_id": broker.id,
        "deal_id": deal.id,
        "type": "note",
        "occurred_at": occurred_at.isoformat(),
    }


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def listing_copy_payload(broker: Broker, deal: Deal, name: str) -> dict[str, object]:
    return {
        "deal_id": deal.id,
        "type": "listing_copy",
        "name": name,
        "copy": {"headline": name},
        "hypothesis": "A clearer headline lifts buyer-initiated contacts.",
        "expected_metric": "buyer_initiated_contact",
        "expected_direction": "increase",
        "created_by_broker_id": broker.id,
    }


# --- releasing -----------------------------------------------------------------------------


def test_only_items_due_by_the_new_now_are_released(db: Session) -> None:
    broker, deal = add_world(db)
    schedule(db, MON_WEEK_1, TimelineKind.EVENT, **note(broker, deal, MON_WEEK_1))
    schedule(db, MON_WEEK_2, TimelineKind.EVENT, **note(broker, deal, MON_WEEK_2))

    result = advance_week(db, 1)

    assert result.released == {"event": 1}
    event = db.scalars(select(Event)).one()
    assert event.occurred_at == MON_WEEK_1
    assert event.ingested_at == MON_WEEK_1
    pending = db.scalars(select(SimTimelineItem).where(SimTimelineItem.released_at.is_(None)))
    assert [item.release_at for item in pending] == [MON_WEEK_2]


def test_item_at_the_first_instant_of_a_week_belongs_to_that_week(db: Session) -> None:
    broker, deal = add_world(db)
    schedule(db, SIM_START, TimelineKind.EVENT, **note(broker, deal, SIM_START))

    advance_week(db, 1)  # week 1 includes its first instant, SIM_START

    assert count(db, Event) == 1


def test_late_event_keeps_when_it_happened_but_arrives_later(db: Session) -> None:
    broker, deal = add_world(db)
    schedule(db, MON_WEEK_2, TimelineKind.EVENT, **note(broker, deal, MON_WEEK_1))

    advance_week(db, 1)
    assert count(db, Event) == 0  # it happened in week 1, but hasn't arrived yet

    advance_week(db, 2)
    event = db.scalars(select(Event)).one()
    assert event.occurred_at == MON_WEEK_1
    assert event.ingested_at == MON_WEEK_2


def test_released_items_are_never_applied_twice(db: Session) -> None:
    broker, deal = add_world(db)
    schedule(db, MON_WEEK_1, TimelineKind.EVENT, **note(broker, deal, MON_WEEK_1))

    advance_week(db, 1)
    advance_week(db, 2)

    assert count(db, Event) == 1


# --- each kind of change -------------------------------------------------------------------


def test_same_instant_changes_apply_in_script_order(db: Session) -> None:
    broker, deal = add_world(db)
    # An LOI that falls through within the same moment: live -> loi -> live.
    for stage in ("loi", "live"):
        schedule(
            db,
            MON_WEEK_1,
            TimelineKind.STAGE_CHANGE,
            deal_id=deal.id,
            to_stage=stage,
            by_broker_id=broker.id,
        )

    advance_week(db, 1)

    assert deal.stage is DealStage.LIVE
    history = db.scalars(select(DealStageChange).order_by(DealStageChange.id)).all()
    assert [(h.from_stage, h.to_stage) for h in history] == [
        (DealStage.LIVE, DealStage.LOI),
        (DealStage.LOI, DealStage.LIVE),
    ]


def test_new_listing_copy_ends_the_previous_version(db: Session) -> None:
    broker, deal = add_world(db)
    db.add(
        Campaign(
            deal_id=deal.id,
            type=CampaignType.LISTING_COPY,
            name="Headline v1",
            copy_json={"headline": "v1"},
            hypothesis="Baseline copy.",
            expected_metric=FunnelMetric.NDA_SIGNED,
            expected_direction=ExpectedDirection.INCREASE,
            started_at=SIM_START - timedelta(days=7),
            created_by_broker_id=broker.id,
        )
    )
    schedule(
        db,
        MON_WEEK_1,
        TimelineKind.CAMPAIGN_START,
        **listing_copy_payload(broker, deal, "Headline v2"),
    )

    advance_week(db, 1)

    versions = {c.name: c for c in db.scalars(select(Campaign))}
    assert versions["Headline v1"].ended_at == MON_WEEK_1
    assert versions["Headline v2"].started_at == MON_WEEK_1
    assert versions["Headline v2"].ended_at is None


def test_checklist_update_sets_status_and_its_date(db: Session) -> None:
    broker, deal = add_world(db)
    db.add(ChecklistItem(deal_id=deal.id, key="pnl_24m", label="P&L (24 months)"))
    schedule(
        db,
        MON_WEEK_1,
        TimelineKind.CHECKLIST_UPDATE,
        deal_id=deal.id,
        key="pnl_24m",
        status="requested",
    )

    advance_week(db, 1)

    item = db.scalars(select(ChecklistItem)).one()
    assert item.status is ChecklistStatus.REQUESTED
    assert item.requested_at == MON_WEEK_1


def test_scripted_request_records_the_buyers_waiting_on_it(db: Session) -> None:
    broker, deal = add_world(db)
    ava = Buyer(display_name="Ava Lindqvist", created_by_broker_id=broker.id, created_at=SIM_START)
    db.add_all([ava, ChecklistItem(deal_id=deal.id, key="pnl_24m", label="P&L (24 months)")])
    db.flush()
    schedule(
        db,
        MON_WEEK_1,
        TimelineKind.CHECKLIST_UPDATE,
        deal_id=deal.id,
        key="pnl_24m",
        status="requested",
        for_buyer_ids=[ava.id],
    )

    advance_week(db, 1)

    request = db.scalars(select(SellerRequest)).one()
    assert (request.buyer_id, request.requested_at, request.logged_by_broker_id) == (
        ava.id,
        MON_WEEK_1,
        deal.owner_broker_id,
    )


def test_checklist_update_never_moves_an_item_backwards(db: Session) -> None:
    """A broker marked the P&L verified by hand; the script's later "received" is ignored."""
    broker, deal = add_world(db)
    db.add(
        ChecklistItem(
            deal_id=deal.id,
            key="pnl_24m",
            label="P&L (24 months)",
            status=ChecklistStatus.VERIFIED,
            verified_at=SIM_START,
        )
    )
    schedule(
        db,
        MON_WEEK_1,
        TimelineKind.CHECKLIST_UPDATE,
        deal_id=deal.id,
        key="pnl_24m",
        status="received",
    )

    advance_week(db, 1)

    item = db.scalars(select(ChecklistItem)).one()
    assert (item.status, item.verified_at, item.received_at) == (
        ChecklistStatus.VERIFIED,
        SIM_START,
        None,
    )


def test_checklist_statuses_rank_in_life_order() -> None:
    assert [s.rank for s in ChecklistStatus] == [0, 1, 2, 3]
    assert ChecklistStatus.NOT_REQUESTED.date_field is None
    assert ChecklistStatus.RECEIVED.date_field == "received_at"


def test_item_referring_to_something_missing_is_an_error(db: Session) -> None:
    broker, deal = add_world(db)
    schedule(
        db,
        MON_WEEK_1,
        TimelineKind.CHECKLIST_UPDATE,
        deal_id=deal.id,
        key="does_not_exist",
        status="requested",
    )

    with pytest.raises(TimelineError, match="does_not_exist"):
        advance_week(db, 1)
