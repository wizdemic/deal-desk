"""Checklist status changes and hand-logged seller blockers (SPEC F0.8, step 6a)."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dealdesk.clock import get_clock, week_start
from dealdesk.models import Broker, Buyer, ChecklistItem, Deal, SellerBlocker
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.seller import BlockerKind, ChecklistStatus

NOW = week_start(3)  # the clock after week 2
EARLIER = week_start(2)


class World:
    def __init__(self, db: Session) -> None:
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        self.alex = Broker(name="Alex Tan", email="alex@dealdesk.test", password_hash="!")
        db.add_all([self.nigel, self.alex])
        db.flush()
        self.deal = Deal(
            owner_broker_id=self.nigel.id,
            name="Bluepine Sync",
            slug="bluepine-sync",
            business_model=BusinessModel.SAAS,
            stage=DealStage.LIVE,
            asking_price=Decimal("250000.00"),
            profile_json={},
        )
        db.add(self.deal)
        db.flush()
        self.pnl = ChecklistItem(
            deal_id=self.deal.id,
            key="pnl_24m",
            label="P&L (24 months)",
            status=ChecklistStatus.REQUESTED,
            requested_at=EARLIER,
        )
        db.add(self.pnl)
        db.flush()
        get_clock(db).sim_now = NOW


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def put_status(client: TestClient, status: str, key: str = "pnl_24m"):
    return client.put(f"/api/deals/bluepine-sync/checklist/{key}", json={"status": status})


# --- checklist ---------------------------------------------------------------------------------


def test_moving_forward_stamps_the_new_date_and_keeps_earlier_ones(client, world, db):
    body = put_status(client, "received").json()
    assert body["status"] == "received"
    assert body["requested_at"].startswith("2027-01-11")  # EARLIER, kept
    assert body["received_at"].startswith("2027-01-18")  # NOW
    db.refresh(world.pnl)
    assert world.pnl.received_at == NOW


def test_skipping_ahead_does_not_invent_dates_for_skipped_steps(client, world):
    put_status(client, "not_requested")
    body = put_status(client, "verified").json()
    assert (body["requested_at"], body["received_at"]) == (None, None)
    assert body["verified_at"].startswith("2027-01-18")


def test_moving_back_clears_the_undone_dates(client, world):
    put_status(client, "verified")
    body = put_status(client, "requested").json()
    assert body["status"] == "requested"
    assert body["requested_at"].startswith("2027-01-11")  # still the original request
    assert (body["received_at"], body["verified_at"]) == (None, None)
    assert put_status(client, "not_requested").json()["requested_at"] is None


def test_setting_the_same_status_changes_nothing(client, world, db):
    put_status(client, "requested")
    db.refresh(world.pnl)
    assert world.pnl.requested_at == EARLIER


def test_unknown_item_or_status(client, world):
    assert put_status(client, "received", key="nope").status_code == 404
    assert (
        client.put("/api/deals/nope/checklist/pnl_24m", json={"status": "received"}).status_code
        == 404
    )
    assert put_status(client, "lost").status_code == 422


# --- blockers -----------------------------------------------------------------------------------


def test_log_and_resolve_a_blocker(client, world):
    response = client.post(
        "/api/deals/bluepine-sync/blockers",
        json={"kind": "financials", "description": "  No 2024 P&L yet  "},
        headers={"X-Broker-Id": str(world.alex.id)},
    )
    assert response.status_code == 201
    blocker = response.json()
    assert (blocker["kind"], blocker["description"], blocker["logged_by"]["name"]) == (
        "financials",
        "No 2024 P&L yet",
        "Alex Tan",
    )
    assert blocker["opened_at"].startswith("2027-01-18") and blocker["resolved_at"] is None

    resolved = client.put(f"/api/blockers/{blocker['id']}/resolve").json()
    assert resolved["resolved_at"].startswith("2027-01-18")
    again = client.put(f"/api/blockers/{blocker['id']}/resolve")
    assert again.status_code == 409


def test_blocker_input_is_checked(client, world):
    url = "/api/deals/bluepine-sync/blockers"
    headers = {"X-Broker-Id": str(world.nigel.id)}
    assert client.post(url, json={"description": "x"}).status_code == 401
    assert client.post(url, json={"description": "   "}, headers=headers).status_code == 422
    assert (
        client.post(url, json={"kind": "mood", "description": "x"}, headers=headers).status_code
        == 422
    )
    defaulted = client.post(url, json={"description": "Seller on holiday"}, headers=headers).json()
    assert defaulted["kind"] == "other"
    assert (
        client.post(
            "/api/deals/nope/blockers", json={"description": "x"}, headers=headers
        ).status_code
        == 404
    )
    assert client.put("/api/blockers/999999/resolve").status_code == 404


def test_deal_page_lists_open_blockers_oldest_first_then_resolved(client, world, db):
    def blocker(description, opened, resolved=None):
        db.add(
            SellerBlocker(
                deal_id=world.deal.id,
                kind=BlockerKind.DOCUMENTS,
                description=description,
                opened_at=opened,
                resolved_at=resolved,
                logged_by_broker_id=world.nigel.id,
            )
        )

    blocker("newer open", EARLIER)
    blocker("older open", week_start(1))
    blocker("fixed early", week_start(1), EARLIER)
    blocker("fixed late", week_start(1), NOW)
    db.flush()
    blockers = client.get("/api/deals/bluepine-sync").json()["blockers"]
    assert [b["description"] for b in blockers] == [
        "older open",
        "newer open",
        "fixed late",
        "fixed early",
    ]


# --- buyers waiting on the seller ---------------------------------------------------------------


def buyer(db: Session, world: World, name: str) -> Buyer:
    b = Buyer(display_name=name, created_by_broker_id=world.nigel.id, created_at=EARLIER)
    db.add(b)
    db.flush()
    return b


def add_buyers(client: TestClient, ids: list[int], key: str = "pnl_24m", by: int | None = None):
    headers = {"X-Broker-Id": str(by)} if by else {}
    return client.post(
        f"/api/deals/bluepine-sync/checklist/{key}/buyers", json={"buyer_ids": ids}, headers=headers
    )


def test_buyers_can_be_added_to_a_requested_item_once_each(client, world, db):
    ava, ben = buyer(db, world, "Ava Lindqvist"), buyer(db, world, "Ben Hartlow")
    body = add_buyers(client, [ben.id], by=world.alex.id).json()
    assert body["wanted_by"] == [{"id": ben.id, "name": "Ben Hartlow"}]
    body = add_buyers(client, [ava.id, ben.id, ava.id], by=world.nigel.id).json()
    assert [w["name"] for w in body["wanted_by"]] == ["Ava Lindqvist", "Ben Hartlow"]

    page = client.get("/api/deals/bluepine-sync").json()
    assert [w["name"] for w in page["checklist"]["items"][0]["wanted_by"]] == [
        "Ava Lindqvist",
        "Ben Hartlow",
    ]


def test_adding_buyers_needs_a_requested_item_and_real_buyers(client, world, db):
    ava = buyer(db, world, "Ava Lindqvist")
    assert add_buyers(client, [999_999], by=world.nigel.id).status_code == 422
    assert add_buyers(client, [], by=world.nigel.id).status_code == 422
    put_status(client, "received")
    assert add_buyers(client, [ava.id], by=world.nigel.id).status_code == 409
    assert add_buyers(client, [ava.id], key="nope", by=world.nigel.id).status_code == 404


def test_a_blocker_can_name_the_buyers_waiting_on_it(client, world, db):
    ava = buyer(db, world, "Ava Lindqvist")
    response = client.post(
        "/api/deals/bluepine-sync/blockers",
        json={"description": "No ads access", "for_buyer_ids": [ava.id]},
        headers={"X-Broker-Id": str(world.nigel.id)},
    )
    assert response.status_code == 201
    assert response.json()["wanted_by"] == [{"id": ava.id, "name": "Ava Lindqvist"}]
    bad = client.post(
        "/api/deals/bluepine-sync/blockers",
        json={"description": "x", "for_buyer_ids": [999_999]},
        headers={"X-Broker-Id": str(world.nigel.id)},
    )
    assert bad.status_code == 422
