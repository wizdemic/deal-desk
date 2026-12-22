"""The deals list and deal page, on a small hand-built world."""

from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dealdesk.clock import week_start
from dealdesk.models import (
    Broker,
    Buyer,
    Campaign,
    ChecklistItem,
    Deal,
    DealStageChange,
    Event,
)
from dealdesk.models.campaign import CampaignType, ExpectedDirection, FunnelMetric
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.models.seller import ChecklistStatus

WEEK_1 = week_start(1) + timedelta(hours=10)  # Monday 10:00 of sim week 1


class World:
    """Two brokers; Nigel owns two deals, Alex one. Only Nigel's SaaS deal has activity."""

    def __init__(self, db: Session) -> None:
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        self.alex = Broker(name="Alex Tan", email="alex@dealdesk.test", password_hash="!")
        db.add_all([self.nigel, self.alex])
        db.flush()
        self.saas = self._deal(db, self.nigel, "Bluepine Sync", BusinessModel.SAAS)
        self.ecom = self._deal(db, self.nigel, "Amberfold Toys", BusinessModel.ECOM)
        self.agency = self._deal(db, self.alex, "Mosswick SEO Studio", BusinessModel.AGENCY)
        self.buyer = Buyer(
            display_name="Ava Lindqvist", created_by_broker_id=self.nigel.id, created_at=WEEK_1
        )
        db.add(self.buyer)
        db.flush()

    def _deal(self, db: Session, owner: Broker, name: str, model: BusinessModel) -> Deal:
        deal = Deal(
            owner_broker_id=owner.id,
            name=name,
            slug=name.lower().replace(" ", "-"),
            business_model=model,
            stage=DealStage.LIVE,
            asking_price=Decimal("250000.00"),
            ttm_revenue=Decimal("300000.00"),
            ttm_profit=Decimal("80000.00"),
            profile_json={"niche": "testing"},
        )
        db.add(deal)
        db.flush()
        return deal

    def event(self, db: Session, type_: EventType, at, **fields) -> Event:
        event = Event(
            occurred_at=at,
            ingested_at=fields.pop("ingested_at", at),
            broker_id=self.nigel.id,
            deal_id=self.saas.id,
            buyer_id=self.buyer.id,
            type=type_,
            **fields,
        )
        db.add(event)
        db.flush()
        return event


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def as_broker(broker: Broker) -> dict[str, str]:
    return {"X-Broker-Id": str(broker.id)}


# --- the list --------------------------------------------------------------------------------


def test_list_shows_my_deals_by_name(client: TestClient, world: World) -> None:
    response = client.get("/api/deals", headers=as_broker(world.nigel))

    assert response.status_code == 200
    assert [d["name"] for d in response.json()] == ["Amberfold Toys", "Bluepine Sync"]


def test_list_firm_scope_shows_everyone(client: TestClient, world: World) -> None:
    response = client.get("/api/deals?scope=firm", headers=as_broker(world.nigel))

    rows = {d["name"]: d for d in response.json()}
    assert set(rows) == {"Amberfold Toys", "Bluepine Sync", "Mosswick SEO Studio"}
    assert rows["Mosswick SEO Studio"]["owner"] == {"id": world.alex.id, "name": "Alex Tan"}


def test_list_counts_activity_so_far(client: TestClient, world: World, db: Session) -> None:
    world.event(db, EventType.NDA_SIGNED, WEEK_1)
    world.event(db, EventType.OFFER, WEEK_1 + timedelta(days=1))
    last = world.event(
        db, EventType.PASS, WEEK_1 + timedelta(days=2), pass_reason=PassReason.VALUATION
    )

    rows = {d["name"]: d for d in client.get("/api/deals", headers=as_broker(world.nigel)).json()}

    saas, ecom = rows["Bluepine Sync"], rows["Amberfold Toys"]
    assert (saas["ndas"], saas["offers"], saas["passes"]) == (1, 1, 1)
    assert saas["last_activity_at"].startswith(last.occurred_at.date().isoformat())
    assert (ecom["ndas"], ecom["last_activity_at"]) == (0, None)
    assert saas["asking_price"] == 250000  # a number, not "250000.00"


def test_list_needs_a_broker(client: TestClient, world: World) -> None:
    assert client.get("/api/deals").status_code == 401


def test_list_rejects_an_unknown_scope(client: TestClient, world: World) -> None:
    response = client.get("/api/deals?scope=everyone", headers=as_broker(world.nigel))

    assert response.status_code == 422


# --- one deal --------------------------------------------------------------------------------


def test_deal_page_has_numbers_and_owner(client: TestClient, world: World) -> None:
    response = client.get("/api/deals/mosswick-seo-studio")

    assert response.status_code == 200
    deal = response.json()
    assert deal["owner"]["name"] == "Alex Tan"
    assert (deal["asking_price"], deal["ttm_profit"], deal["niche"]) == (250000, 80000, "testing")


def test_unknown_deal_is_404(client: TestClient, world: World) -> None:
    assert client.get("/api/deals/no-such-deal").status_code == 404


def test_deal_page_checklist_progress(client: TestClient, world: World, db: Session) -> None:
    statuses = [ChecklistStatus.VERIFIED, ChecklistStatus.RECEIVED, ChecklistStatus.REQUESTED]
    for n, status in enumerate(statuses):
        db.add(
            ChecklistItem(
                deal_id=world.saas.id,
                key=f"item_{n}",
                label=f"Item {n}",
                status=status,
                requested_at=WEEK_1,
                received_at=WEEK_1,
                verified_at=WEEK_1,
            )
        )
    db.flush()

    checklist = client.get("/api/deals/bluepine-sync").json()["checklist"]

    assert (checklist["total"], checklist["received"], checklist["verified"]) == (3, 2, 1)
    assert [i["key"] for i in checklist["items"]] == ["item_0", "item_1", "item_2"]


def test_deal_page_listing_copies_in_order(client: TestClient, world: World, db: Session) -> None:
    for name, start, end in (
        ("Listing v1", WEEK_1, WEEK_1 + timedelta(days=7)),
        ("Listing v2", WEEK_1 + timedelta(days=7), None),
    ):
        db.add(
            Campaign(
                deal_id=world.saas.id,
                type=CampaignType.LISTING_COPY,
                name=name,
                copy_json={"headline": f"{name} headline"},
                hypothesis="Test.",
                expected_metric=FunnelMetric.BUYER_INITIATED_CONTACT,
                expected_direction=ExpectedDirection.INCREASE,
                started_at=start,
                ended_at=end,
                created_by_broker_id=world.nigel.id,
            )
        )
    db.flush()

    copies = client.get("/api/deals/bluepine-sync").json()["listing_copies"]

    assert [(c["name"], c["ended_at"] is None) for c in copies] == [
        ("Listing v1", False),
        ("Listing v2", True),
    ]
    assert copies[1]["headline"] == "Listing v2 headline"


def test_deal_page_stage_history(client: TestClient, world: World, db: Session) -> None:
    db.add(
        DealStageChange(
            deal_id=world.saas.id,
            from_stage=DealStage.LIVE,
            to_stage=DealStage.LOI,
            at=WEEK_1,
            by_broker_id=world.nigel.id,
        )
    )
    db.flush()

    history = client.get("/api/deals/bluepine-sync").json()["stage_history"]

    assert history == [
        {
            "from_stage": "live",
            "to_stage": "loi",
            "at": history[0]["at"],
            "by": {"id": world.nigel.id, "name": "Nigel"},
        }
    ]


def test_deal_page_recent_events(client: TestClient, world: World, db: Session) -> None:
    world.event(db, EventType.NDA_SIGNED, WEEK_1)
    late_call = world.event(
        db,
        EventType.CALL,
        WEEK_1 + timedelta(days=3),
        direction=Direction.OUTBOUND,
        ingested_at=week_start(2) + timedelta(days=1),  # logged the following week
    )

    events = client.get("/api/deals/bluepine-sync").json()["recent_events"]

    assert [e["type"] for e in events] == ["call", "nda_signed"]  # newest first
    call = events[0]
    assert (call["id"], call["week"], call["late"]) == (late_call.id, 1, True)
    assert call["buyer"] == {"id": world.buyer.id, "name": "Ava Lindqvist"}
    assert call["logged_by"]["name"] == "Nigel"
    assert events[1]["late"] is False


def test_deal_page_caps_recent_events(client: TestClient, world: World, db: Session) -> None:
    for n in range(30):
        world.event(db, EventType.NOTE, WEEK_1 + timedelta(minutes=n))

    events = client.get("/api/deals/bluepine-sync").json()["recent_events"]

    assert len(events) == 25
