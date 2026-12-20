"""The quick-log API: preview writes nothing; saving writes exactly what the preview showed."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.clock import SIM_START, week_start
from dealdesk.models import Broker, Buyer, BuyerIdentity, Campaign, Deal, Event, Touch
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.campaign import CampaignType, ExpectedDirection, FunnelMetric
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.quicklog.parser import PARSER_VERSION


class World:
    def __init__(self, db: Session) -> None:
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        db.add(self.nigel)
        db.flush()
        self.ava = Buyer(
            display_name="Ava Lindqvist", created_by_broker_id=self.nigel.id, created_at=SIM_START
        )
        self.deal = Deal(
            owner_broker_id=self.nigel.id,
            name="Bluepine Sync",
            slug="bluepine-sync",
            business_model=BusinessModel.SAAS,
            stage=DealStage.LIVE,
            asking_price=Decimal(200_000),
        )
        db.add_all([self.ava, self.deal])
        db.flush()
        for kind, value in (
            (IdentityKind.NAME, "ava lindqvist"),
            (IdentityKind.PLATFORM, "avalindqvist"),
        ):
            db.add(BuyerIdentity(buyer_id=self.ava.id, kind=kind, value_normalised=value))
        self.blast = Campaign(
            deal_id=self.deal.id,
            type=CampaignType.DIRECT_OUTREACH,
            name="Founder outreach",
            hypothesis="Test.",
            expected_metric=FunnelMetric.NDA_SIGNED,
            expected_direction=ExpectedDirection.INCREASE,
            started_at=SIM_START,
            created_by_broker_id=self.nigel.id,
        )
        db.add(self.blast)
        db.flush()
        self.headers = {"X-Broker-Id": str(self.nigel.id)}


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def count(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


# --- preview ---------------------------------------------------------------------------------


def test_preview_explains_the_entry_and_writes_nothing(client: TestClient, world, db):
    response = client.post("/api/quicklog/preview", json={"text": "@ava #bluepine msg out thanks"})

    assert response.status_code == 200
    body = response.json()
    assert [t["kind"] for t in body["tokens"]] == ["buyer", "deal", "type", "direction", "unknown"]
    assert body["tokens"][4]["problem"]
    assert (body["buyer"]["status"], body["buyer"]["label"]) == ("found", "Ava Lindqvist")
    assert body["deal"]["id"] == world.deal.id
    assert body["entry"]["type"] == "message" and body["entry"]["note"] == "thanks"
    assert body["ok"] is True and body["problems"] == []
    assert count(db, Event) == 0


def test_preview_lists_candidates_for_a_new_buyer(client: TestClient, world):
    body = client.post("/api/quicklog/preview", json={"text": "@avalindqvst #bluepine msg"}).json()

    assert body["buyer"]["status"] == "new"
    assert body["buyer"]["candidates"][0]["handle"] == "avalindqvist"
    assert body["creates_buyer"] is True


def test_preview_reports_problems(client: TestClient, world):
    body = client.post("/api/quicklog/preview", json={"text": "#nowhere call"}).json()

    assert body["ok"] is False
    assert any("no deal" in p for p in body["problems"])


# --- save ------------------------------------------------------------------------------------


def test_save_writes_the_event_now_as_the_acting_broker(client: TestClient, world, db):
    text = '@ava #bluepine-sync msg out via:email "sent the cohort sheet"'

    response = client.post("/api/quicklog", json={"text": text}, headers=world.headers)

    assert response.status_code == 201
    assert response.json()["buyer"] == {"id": world.ava.id, "name": "Ava Lindqvist"}
    event = db.get(Event, response.json()["event_id"])
    assert (event.type, event.direction, event.channel) == ("message", "outbound", "email")
    assert (event.broker_id, event.buyer_id, event.deal_id) == (
        world.nigel.id,
        world.ava.id,
        world.deal.id,
    )
    assert event.occurred_at == event.ingested_at == SIM_START  # the clock's "now" at week 0
    assert event.note == "sent the cohort sheet"
    assert event.payload_json["quicklog"] == {"text": text, "parser_version": PARSER_VERSION}
    assert event.source_system is None  # typed by a broker, not imported


def test_save_follows_the_clock(client: TestClient, world, db):
    client.post("/api/clock/advance", json={"week": 2})

    response = client.post(
        "/api/quicklog", json={"text": "@ava #bluepine-sync call"}, headers=world.headers
    )

    assert db.get(Event, response.json()["event_id"]).occurred_at == week_start(3)


def test_save_keeps_offer_amounts_pass_reasons_and_topics(client: TestClient, world, db):
    texts = [
        "@ava #bluepine-sync offer:180k",
        "@ava #bluepine-sync pass:valuation",
        "@ava #bluepine-sync q:churn",
    ]
    ids = [
        client.post("/api/quicklog", json={"text": t}, headers=world.headers).json()["event_id"]
        for t in texts
    ]
    offer, passed, question = (db.get(Event, i) for i in ids)

    assert offer.payload_json["amount"] == 180_000
    assert passed.pass_reason == "valuation"
    assert (question.type, question.payload_json["topic"]) == ("diligence_question", "churn")


def test_save_needs_a_broker(client: TestClient, world):
    response = client.post("/api/quicklog", json={"text": "@ava #bluepine-sync call"})

    assert response.status_code == 401


def test_save_refuses_an_incomplete_entry(client: TestClient, world, db):
    response = client.post(
        "/api/quicklog", json={"text": "@ava #bluepine-sync"}, headers=world.headers
    )

    assert response.status_code == 422
    assert "Say what happened" in response.json()["detail"]
    assert count(db, Event) == 0


def test_new_buyer_needs_confirmation(client: TestClient, world, db):
    text = "@daniel #bluepine-sync nda"

    refused = client.post("/api/quicklog", json={"text": text}, headers=world.headers)
    assert refused.status_code == 422
    assert "confirm" in refused.json()["detail"]
    assert count(db, Buyer) == 1

    saved = client.post(
        "/api/quicklog", json={"text": text, "create_buyer": True}, headers=world.headers
    )
    assert saved.status_code == 201
    assert saved.json()["created_buyer"] is True
    assert saved.json()["buyer"]["name"] == "Daniel"
    preview = client.post("/api/quicklog/preview", json={"text": "@daniel call"}).json()
    assert preview["buyer"]["status"] == "found"  # findable by the handle from now on


def test_camp_links_the_event_and_records_one_touch(client: TestClient, world, db):
    text = "@ava #bluepine-sync nda camp:founder"

    first = client.post("/api/quicklog", json={"text": text}, headers=world.headers)
    client.post("/api/quicklog", json={"text": text}, headers=world.headers)

    assert db.get(Event, first.json()["event_id"]).campaign_id == world.blast.id
    assert count(db, Touch) == 1  # the same buyer reporting the same campaign counts once
