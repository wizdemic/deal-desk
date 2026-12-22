"""Loading the seed world into the (rolled-back) test database, then playing it through."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.clock import SIM_START, get_clock
from dealdesk.models import (
    Broker,
    Buyer,
    Campaign,
    ChecklistItem,
    Deal,
    Event,
    SimTimelineItem,
)
from dealdesk.models.core import DealStage
from dealdesk.models.simulation import TimelineKind
from dealdesk.seed.load import SeedError, load_world, reset
from dealdesk.seed.storylines import cast, default_storylines
from dealdesk.seed.world import LISTING_V1, SMALL, build_world
from dealdesk.simulation import advance_week


def count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where))


@pytest.fixture
def small_world():
    return build_world(size=SMALL, storylines=default_storylines())


def test_load_inserts_the_world(db, small_world):
    counts = load_world(db, small_world)
    assert count(db, Broker) == len(small_world.brokers) == counts["brokers"]
    assert count(db, Buyer) == len(small_world.buyers)
    assert count(db, Deal) == len(small_world.deals)
    assert count(db, ChecklistItem) == counts["checklist_items"] > 0
    assert count(db, SimTimelineItem) == len(small_world.script)


def test_load_releases_only_the_history(db, small_world):
    counts = load_world(db, small_world)
    early = [i for i in small_world.script if i.release_at < SIM_START]
    assert counts["released_before_week_1"] == len(early) > 0
    assert count(db, SimTimelineItem, SimTimelineItem.released_at.is_not(None)) == len(early)
    assert db.scalar(select(func.max(Event.ingested_at))) < SIM_START
    clock = get_clock(db)
    assert (clock.current_week, clock.sim_now) == (0, SIM_START)


def test_every_deal_opens_with_listing_copy_v1(db, small_world):
    load_world(db, small_world)
    active = db.scalars(select(Campaign).where(Campaign.ended_at.is_(None))).all()
    assert sorted(c.deal_id for c in active) == sorted(db.scalars(select(Deal.id)))
    assert {c.name for c in active} == {LISTING_V1}


def test_payloads_hold_ids_not_keys(db, small_world):
    load_world(db, small_world)
    for payload in db.scalars(select(SimTimelineItem.payload_json)):
        assert not any(field.endswith(("_key", "_keys")) for field in payload)


def test_load_refuses_a_database_with_data(db, small_world):
    load_world(db, small_world)
    with pytest.raises(SeedError, match="--reset"):
        load_world(db, small_world)


def test_reset_empties_the_database(db, small_world):
    load_world(db, small_world)
    reset(db)
    assert count(db, Deal) == count(db, Event) == count(db, SimTimelineItem) == 0
    load_world(db, small_world)  # loads again, ids restart at 1
    assert db.scalar(select(func.min(Deal.id))) == 1


def test_full_seed_plays_through_all_weeks(db):
    """The demo path: load the full world and advance week by week to the end."""
    world = build_world(storylines=default_storylines())
    load_world(db, world)
    for week in range(1, world.weeks + 1):
        advance_week(db, week)
    assert count(db, SimTimelineItem, SimTimelineItem.released_at.is_(None)) == 0
    events = sum(i.kind is TimelineKind.EVENT for i in world.script)
    assert count(db, Event) == events
    stage = {d.slug: d.stage for d in db.scalars(select(Deal))}
    roles = cast(world)
    assert stage[roles["loi"].key] is DealStage.DD
    assert stage[roles["loi_falls_through"].key] is DealStage.LIVE
    assert stage[roles["withdrawn"].key] is DealStage.WITHDRAWN
    late = count(db, Event, Event.ingested_at > Event.occurred_at)
    assert late >= 2
