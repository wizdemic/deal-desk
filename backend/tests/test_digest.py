"""The weekly digest: its numbers, freezing it on Advance, the late-data banner (step 6d)."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.clock import get_clock, week_start
from dealdesk.digest import (
    DigestPayload,
    Logged,
    generate,
    most_engaged,
    pass_themes,
    started_contacts,
    urgency,
    week_counts,
)
from dealdesk.models import (
    Broker,
    Buyer,
    ChecklistItem,
    Deal,
    Digest,
    Event,
    SellerBlocker,
    SellerRequest,
)
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.models.seller import BlockerKind, ChecklistStatus
from dealdesk.seed.load import load_world
from dealdesk.seed.storylines import default_storylines
from dealdesk.seed.world import build_world
from dealdesk.simulation import advance_week

IN, OUT = Direction.INBOUND, Direction.OUTBOUND
W2, W3 = week_start(2), week_start(3)


def logged(day: float, type: EventType, direction=None, buyer=1, arrived: float | None = None,
           reason: PassReason | None = None) -> Logged:  # fmt: skip
    at = W2 + timedelta(days=day)
    return Logged(buyer, type, direction, at, W2 + timedelta(days=arrived or day), reason)


# --- the numbers ----------------------------------------------------------------------------------


def test_a_reply_is_not_a_buyer_initiated_contact():
    events = [
        logged(0, EventType.MESSAGE, IN),  # started it
        logged(1, EventType.MESSAGE, OUT),
        logged(2, EventType.MESSAGE, IN),  # replying within 7 days
        logged(9, EventType.MESSAGE, IN),  # quiet for 8 days: started again
    ]
    assert [e.occurred_at.day for e in started_contacts(events)] == [11, 20]


def test_week_counts_use_the_week_each_event_arrived():
    events = [
        logged(1, EventType.NDA_SIGNED, IN),
        logged(2, EventType.CALL, OUT),
        logged(3, EventType.OFFER, IN),
        logged(4, EventType.PASS, IN, buyer=2, reason=PassReason.VALUATION),
        logged(5, EventType.MESSAGE, IN, buyer=3),
        logged(6, EventType.NDA_SIGNED, IN, buyer=4, arrived=8),  # late: counts next week
        logged(-3, EventType.NDA_SIGNED, IN, buyer=5),  # last week
    ]
    assert week_counts(events, W2, W3).model_dump() == {
        "ndas": 1,
        "contacts": 1,
        "calls": 1,
        "offers": 1,
        "passes": 1,
    }
    assert week_counts(events, W3, week_start(4)).ndas == 1
    assert week_counts(events, week_start(1), W2).ndas == 1


def test_most_engaged_leaves_out_buyers_who_passed_and_breaks_ties_by_recency():
    events = [
        logged(0, EventType.DILIGENCE_QUESTION, IN, buyer=1),  # contact + question
        logged(1, EventType.CALL, OUT, buyer=1),
        logged(0, EventType.MESSAGE, IN, buyer=2),
        logged(3, EventType.MESSAGE, IN, buyer=3),  # same score as 2, more recent
        logged(0, EventType.DILIGENCE_QUESTION, IN, buyer=4),
        logged(2, EventType.CALL, OUT, buyer=4),
        logged(4, EventType.PASS, IN, buyer=4, reason=PassReason.TIMING),
    ]
    assert most_engaged(events) == [(1, 1, 1, 1), (3, 1, 0, 0), (2, 1, 0, 0)]


def test_pass_themes_this_week_most_common_first():
    events = [
        logged(1, EventType.PASS, IN, 1, reason=PassReason.TIMING),
        logged(2, EventType.PASS, IN, 2, reason=PassReason.VALUATION),
        logged(3, EventType.PASS, IN, 3, reason=PassReason.VALUATION),
        logged(-1, EventType.PASS, IN, 4, reason=PassReason.TIMING),  # last week
    ]
    assert [(t.reason, t.count) for t in pass_themes(events, W2, W3)] == [
        (PassReason.VALUATION, 2),
        (PassReason.TIMING, 1),
    ]


def test_urgency_v1():
    assert urgency(waiting=2, oldest_seller_days=14, stalled=True).score == 13.0
    assert urgency(waiting=0, oldest_seller_days=10, stalled=False).score == 1.4
    assert urgency(0, 0, False).score == 0


# --- generating, against the database -------------------------------------------------------------

NOW = week_start(3)  # the moment after week 2


class World:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.nigel = Broker(name="Nigel Ang", email="nigel@dealdesk.test", password_hash="!")
        self.alex = Broker(name="Alex Tan", email="alex@dealdesk.test", password_hash="!")
        db.add_all([self.nigel, self.alex])
        db.flush()
        self.deal = self._deal("Bluepine Sync", self.nigel)
        self.quiet = self._deal("Amberfold Fitness", self.nigel)
        self.closed = self._deal("Larkspur Lane", self.nigel, DealStage.CLOSED_WON)
        self.theirs = self._deal("Mosswick SEO Studio", self.alex)
        self.ava = self._buyer("Ava Lindqvist")
        self.ben = self._buyer("Ben Hartlow")
        db.add(
            ChecklistItem(
                deal_id=self.deal.id,
                key="pnl",
                label="P&L (24 months)",
                status=ChecklistStatus.REQUESTED,
                requested_at=NOW - timedelta(days=14),
            )
        )
        db.add(
            SellerBlocker(
                deal_id=self.quiet.id,
                kind=BlockerKind.ACCESS,
                description="No access to the ads account",
                opened_at=NOW - timedelta(days=7),
                logged_by_broker_id=self.nigel.id,
            )
        )
        clock = get_clock(db)
        clock.current_week, clock.sim_now = 2, NOW
        db.flush()

    def _deal(self, name: str, owner: Broker, stage: DealStage = DealStage.LIVE) -> Deal:
        slug = name.lower().replace(" ", "-")
        deal = Deal(
            owner_broker_id=owner.id,
            name=name,
            slug=slug,
            business_model=BusinessModel.SAAS,
            stage=stage,
            asking_price=Decimal("250000.00"),
            profile_json={},
        )
        self.db.add(deal)
        self.db.flush()
        return deal

    def _buyer(self, name: str) -> Buyer:
        buyer = Buyer(display_name=name, created_by_broker_id=self.nigel.id, created_at=NOW)
        self.db.add(buyer)
        self.db.flush()
        return buyer

    def log(self, deal: Deal, buyer: Buyer, at: datetime, type: EventType, direction=IN,
            arrived: datetime | None = None, note: str | None = None) -> Event:  # fmt: skip
        event = Event(
            occurred_at=at,
            ingested_at=arrived or at,
            broker_id=self.nigel.id,
            deal_id=deal.id,
            buyer_id=buyer.id,
            type=type,
            direction=direction,
            note=note,
            payload_json={},
        )
        self.db.add(event)
        self.db.flush()
        return event

    def digest(self, broker: Broker, week: int = 2) -> DigestPayload:
        row = self.db.scalars(
            select(Digest).where(Digest.broker_id == broker.id, Digest.sim_week == week)
        ).one()
        return DigestPayload.model_validate(row.payload_json)


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def test_one_digest_per_broker_and_week_and_only_once(world, db):
    assert generate(db, 2, NOW) == 2
    assert generate(db, 2, NOW) == 0  # already frozen
    row = db.scalars(select(Digest).where(Digest.broker_id == world.nigel.id)).one()
    assert (row.sim_week, row.created_at, row.rules_version) == (2, NOW, "rules.v1")


def test_the_digest_lists_waiting_buyers_and_seller_chases_on_my_deals(world, db):
    world.log(world.deal, world.ava, NOW - timedelta(days=4), EventType.MESSAGE, note="Churn?")
    world.log(world.quiet, world.ben, NOW - timedelta(days=3), EventType.CALL_REQUESTED)
    world.log(world.theirs, world.ava, NOW - timedelta(days=5), EventType.MESSAGE)  # Alex's
    generate(db, 2, NOW)

    mine = world.digest(world.nigel)
    assert [(w.deal.name, w.buyer.name, w.hours) for w in mine.waiting] == [
        ("Bluepine Sync", "Ava Lindqvist", 96),  # longest wait first
        ("Amberfold Fitness", "Ben Hartlow", 72),
    ]
    assert mine.waiting[0].wording == "Ava Lindqvist messaged 4 days ago and hasn't had a reply"
    assert "> Churn?" in mine.waiting[0].draft
    assert [(s.deal.name, len(s.items), len(s.blockers)) for s in mine.seller] == [
        ("Bluepine Sync", 1, 0),  # 14 days overdue
        ("Amberfold Fitness", 0, 1),  # 7 days
    ]
    assert [w.deal.name for w in world.digest(world.alex).waiting] == ["Mosswick SEO Studio"]


def test_the_digest_names_who_waits_on_seller_items(world, db):
    item = db.scalars(select(ChecklistItem)).one()
    db.add(
        SellerRequest(
            buyer_id=world.ava.id,
            checklist_item_id=item.id,
            requested_at=NOW - timedelta(days=10),
            logged_by_broker_id=world.nigel.id,
        )
    )
    world.log(world.deal, world.ava, NOW - timedelta(days=4), EventType.MESSAGE)
    generate(db, 2, NOW)

    mine = world.digest(world.nigel)
    [chase] = [s for s in mine.seller if s.deal.name == "Bluepine Sync"]
    assert chase.items[0].buyers == ["Ava Lindqvist"]
    assert chase.wording == (
        "Chase the seller for P&L (24 months), wanted by Ava Lindqvist: overdue up to 14 days"
    )
    assert mine.waiting[0].also_waiting_on == ["P&L (24 months)"]


def test_digests_stored_before_v2_still_read(world, db):
    generate(db, 2, NOW)
    row = db.scalars(select(Digest).where(Digest.broker_id == world.nigel.id)).one()
    old = dict(row.payload_json, digest_version="digest.v1")
    for chase in old["seller"]:
        for item in chase["items"]:
            del item["buyers"]
    for wait in old["waiting"]:
        del wait["also_waiting_on"]
    payload = DigestPayload.model_validate(old)
    assert all(i.buyers == [] for c in payload.seller for i in c.items)


def test_deal_cards_for_active_deals_most_urgent_first(world, db):
    world.log(world.quiet, world.ava, NOW - timedelta(days=4), EventType.MESSAGE)
    world.log(world.quiet, world.ben, NOW - timedelta(days=3), EventType.NDA_SIGNED)
    world.log(world.quiet, world.ben, NOW - timedelta(days=9), EventType.NDA_SIGNED)
    generate(db, 2, NOW)

    cards = world.digest(world.nigel).deals
    assert [c.deal.name for c in cards] == ["Amberfold Fitness", "Bluepine Sync"]  # not closed
    quiet, deal = cards
    assert quiet.urgency.model_dump() == {
        "score": 4.0,  # 3 for Ava waiting + 7 days of blocker / 7
        "waiting": 1,
        "oldest_seller_days": 7,
        "stalled": False,
    }
    assert (quiet.this_week.ndas, quiet.this_week.contacts, quiet.last_week.ndas) == (1, 1, 1)
    assert [e.buyer.name for e in quiet.engaged] == ["Ava Lindqvist"]
    assert deal.checklist.model_dump() == {"total": 1, "received": 0, "verified": 0}
    assert deal.urgency.score == 2.0


def test_deal_cards_show_up_to_three_open_steps(world, db):
    world.log(world.deal, world.ava, NOW - timedelta(days=4), EventType.MESSAGE)
    world.log(world.deal, world.ben, NOW - timedelta(days=4), EventType.MESSAGE)
    advance_week(db, 3)  # syncs steps for week 3, then freezes its digest

    [deal] = [c for c in world.digest(world.nigel, 3).deals if c.deal.name == "Bluepine Sync"]
    assert [(s.rule_id, s.status) for s in deal.steps] == [
        ("R1", "proposed"),
        ("R1", "proposed"),
        ("R3", "proposed"),
    ]


def test_a_frozen_digest_never_changes(world, db):
    generate(db, 2, NOW)
    before = world.digest(world.nigel)
    world.log(world.deal, world.ava, NOW - timedelta(days=4), EventType.MESSAGE, arrived=NOW)
    generate(db, 2, NOW)
    assert world.digest(world.nigel) == before


def test_jumping_weeks_freezes_each_week_on_the_way(world, db):
    result = advance_week(db, 5)
    assert result.digests == 6  # weeks 3, 4 and 5, for both brokers
    weeks = db.scalars(select(Digest.sim_week).where(Digest.broker_id == world.nigel.id))
    assert sorted(weeks) == [3, 4, 5]


# --- the API --------------------------------------------------------------------------------------


def get(client: TestClient, broker: Broker, path: str):
    return client.get(path, headers={"X-Broker-Id": str(broker.id)})


def test_the_api_reads_my_digests_and_counts_late_events(client, world, db):
    advance_week(db, 3)
    advance_week(db, 4)
    assert [r["week"] for r in get(client, world.nigel, "/api/digests").json()] == [4, 3]

    body = get(client, world.nigel, "/api/digests/3").json()
    assert (body["week"], body["late_events"]) == (3, 0)
    assert body["payload"]["digest_version"] == "digest.v2"

    # Logged now, about a call last Thursday (week 4) and one in week 3.
    now = get_clock(db).sim_now
    world.log(world.deal, world.ava, now - timedelta(days=4), EventType.CALL, OUT, arrived=now)
    world.log(world.deal, world.ben, now - timedelta(days=9), EventType.CALL, OUT, arrived=now)
    world.log(world.theirs, world.ben, now - timedelta(days=4), EventType.CALL, OUT, arrived=now)
    assert get(client, world.nigel, "/api/digests/4").json()["late_events"] == 1  # not Alex's
    assert get(client, world.nigel, "/api/digests/3").json()["late_events"] == 1

    assert get(client, world.nigel, "/api/digests/9").status_code == 404


def put_pulse(client: TestClient, broker: Broker, week: int, slug: str, score: int):
    return client.put(
        f"/api/digests/{week}/pulse/{slug}",
        json={"score": score},
        headers={"X-Broker-Id": str(broker.id)},
    )


def test_the_pulse_is_scored_once_per_deal_for_the_latest_week(client, world, db):
    advance_week(db, 3)
    body = put_pulse(client, world.nigel, 3, "bluepine-sync", 2).json()
    assert (body["score"], body["answered_at"][:10]) == (2, "2027-01-25")
    put_pulse(client, world.nigel, 3, "bluepine-sync", 4)  # changed their mind
    read = get(client, world.nigel, "/api/digests/3").json()
    assert (read["pulse_open"], read["pulses"]) == (True, {"bluepine-sync": 4})
    assert get(client, world.alex, "/api/digests/3").json()["pulses"] == {}  # per broker

    advance_week(db, 4)
    assert get(client, world.nigel, "/api/digests/3").json()["pulse_open"] is False
    assert put_pulse(client, world.nigel, 3, "bluepine-sync", 5).status_code == 409


def test_the_pulse_is_only_for_my_active_deal_cards(client, world, db):
    advance_week(db, 3)
    assert put_pulse(client, world.nigel, 3, "mosswick-seo-studio", 3).status_code == 404
    assert put_pulse(client, world.nigel, 3, "larkspur-lane", 3).status_code == 404  # closed
    assert put_pulse(client, world.nigel, 3, "bluepine-sync", 6).status_code == 422
    assert put_pulse(client, world.nigel, 9, "bluepine-sync", 3).status_code == 404


# --- the seed -------------------------------------------------------------------------------------


def test_eight_weeks_of_seed_digests(db):
    world = build_world(seed=42, storylines=default_storylines())
    load_world(db, world)
    for week in range(1, 9):
        assert advance_week(db, week).digests == len(world.brokers)

    you = db.scalars(select(Broker).where(Broker.email == world.you.email)).one()
    rows = db.scalars(select(Digest).where(Digest.broker_id == you.id)).all()
    assert sorted(r.sim_week for r in rows) == list(range(1, 9))
    for row in rows:
        payload = DigestPayload.model_validate(row.payload_json)
        scores = [c.urgency.score for c in payload.deals]
        assert scores == sorted(scores, reverse=True)
        hours = [w.hours for w in payload.waiting]
        assert hours == sorted(hours, reverse=True)
        assert all(len(c.steps) <= 3 and len(c.engaged) <= 3 for c in payload.deals)
    last = DigestPayload.model_validate(max(rows, key=lambda r: r.sim_week).payload_json)
    assert last.waiting and last.seller and last.deals
