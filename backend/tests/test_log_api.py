"""The log API: the form's fields saved as one event, with the shorthand's rules and defaults."""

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
from dealdesk.quicklog.form import FORM_VERSION


class World:
    def __init__(self, db: Session) -> None:
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        db.add(self.nigel)
        db.flush()
        self.ava = Buyer(
            display_name="Ava Lindqvist", created_by_broker_id=self.nigel.id, created_at=SIM_START
        )
        self.deal, self.other = (
            Deal(
                owner_broker_id=self.nigel.id,
                name=name,
                slug=slug,
                business_model=BusinessModel.SAAS,
                stage=DealStage.LIVE,
                asking_price=Decimal(200_000),
            )
            for name, slug in (
                ("Bluepine Sync", "bluepine-sync"),
                ("Larkfield Box", "larkfield-box"),
            )
        )
        db.add_all([self.ava, self.deal, self.other])
        db.flush()
        db.add(
            BuyerIdentity(
                buyer_id=self.ava.id, kind=IdentityKind.NAME, value_normalised="ava lindqvist"
            )
        )
        self.blast, self.elsewhere = (
            Campaign(
                deal_id=deal.id,
                type=CampaignType.DIRECT_OUTREACH,
                name="Founder outreach",
                hypothesis="Test.",
                expected_metric=FunnelMetric.NDA_SIGNED,
                expected_direction=ExpectedDirection.INCREASE,
                started_at=SIM_START,
                created_by_broker_id=self.nigel.id,
            )
            for deal in (self.deal, self.other)
        )
        db.add_all([self.blast, self.elsewhere])
        db.flush()
        self.headers = {"X-Broker-Id": str(self.nigel.id)}

    def entry(self, **fields) -> dict:
        """Ava on Bluepine, plus the fields given; None leaves a field out, e.g. buyer_id=None."""
        body = {"buyer_id": self.ava.id, "deal": self.deal.slug} | fields
        return {key: value for key, value in body.items() if value is not None}


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def log(client: TestClient, world: World, body: dict):
    return client.post("/api/log", json=body, headers=world.headers)


def count(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


# --- saving ----------------------------------------------------------------------------------


def test_saves_the_event_now_as_the_acting_broker(client: TestClient, world, db):
    response = log(client, world, world.entry(type="call", note="  wants the cohort sheet "))

    assert response.status_code == 201
    assert response.json() == {
        "event_id": response.json()["event_id"],
        "buyer": {"id": world.ava.id, "name": "Ava Lindqvist"},
        "created_buyer": False,
    }
    event = db.get(Event, response.json()["event_id"])
    assert (event.broker_id, event.buyer_id, event.deal_id) == (
        world.nigel.id,
        world.ava.id,
        world.deal.id,
    )
    assert event.occurred_at == event.ingested_at == SIM_START  # the clock's "now" at week 0
    assert event.note == "wants the cohort sheet"  # trimmed
    assert event.payload_json == {"form": {"version": FORM_VERSION}}
    assert event.source_system is None  # typed by a broker, not imported


def test_follows_the_clock(client: TestClient, world, db):
    client.post("/api/clock/advance", json={"week": 2})

    response = log(client, world, world.entry(type="call"))

    assert db.get(Event, response.json()["event_id"]).occurred_at == week_start(3)


@pytest.mark.parametrize(
    ("kind", "direction", "channel"),
    [
        ("call", "outbound", "phone"),
        ("message", "outbound", "platform"),
        ("meeting", "outbound", "platform"),
        ("nda_signed", "inbound", "platform"),
        ("pass", "inbound", "platform"),
    ],
)
def test_unset_direction_and_channel_take_the_shorthands_defaults(
    client: TestClient, world, db, kind, direction, channel
):
    reason = "valuation" if kind == "pass" else None
    response = log(client, world, world.entry(type=kind, pass_reason=reason))

    event = db.get(Event, response.json()["event_id"])
    assert (event.direction, event.channel) == (direction, channel)


def test_a_chosen_direction_and_channel_win(client: TestClient, world, db):
    body = world.entry(type="message", direction="inbound", channel="email")

    event = db.get(Event, log(client, world, body).json()["event_id"])

    assert (event.direction, event.channel) == ("inbound", "email")


def test_a_note_can_be_about_a_deal_alone_and_has_no_direction(client: TestClient, world, db):
    body = world.entry(type="note", buyer_id=None, note="seller on holiday until the 20th")

    response = log(client, world, body)

    assert response.status_code == 201 and response.json()["buyer"] is None
    event = db.get(Event, response.json()["event_id"])
    assert (event.buyer_id, event.direction, event.channel) == (None, None, None)


def test_offers_passes_and_questions_keep_their_values(client: TestClient, world, db):
    bodies = [
        world.entry(type="offer", amount=180_000),
        world.entry(type="pass", pass_reason="valuation"),
        world.entry(type="diligence_question", topic=" churn "),
    ]
    offer, passed, question = (
        db.get(Event, log(client, world, body).json()["event_id"]) for body in bodies
    )

    assert offer.payload_json["amount"] == 180_000
    assert passed.pass_reason == "valuation"
    assert (question.direction, question.payload_json["topic"]) == ("inbound", "churn")


def test_needs_a_broker(client: TestClient, world):
    response = client.post("/api/log", json=world.entry(type="call"))

    assert response.status_code == 401


# --- refusing --------------------------------------------------------------------------------

# Each body is world.entry(**fields); "drop" removes the default buyer or deal.
REFUSALS = [
    ({"type": "call", "drop": ["buyer_id", "deal"]}, "Pick a buyer or a deal, or both."),
    ({"type": "nda_signed", "drop": ["deal"]}, "An NDA needs both a buyer and a deal."),
    ({"type": "offer"}, "An offer needs an amount."),
    ({"type": "call", "amount": 5}, "Only an offer has an amount."),
    ({"type": "pass"}, "A pass needs a reason."),
    ({"type": "message", "pass_reason": "valuation"}, "Only a pass has a reason."),
    ({"type": "diligence_question", "topic": "  "}, "A question needs a topic."),
    ({"type": "note", "note": " "}, "Write the note."),
    ({"type": "note", "note": "x", "direction": "inbound"}, "A note has no direction"),
    ({"type": "correction"}, "A correction can't be logged by hand."),
    ({"type": "call", "deal": "nope"}, "That deal doesn't exist."),
    ({"type": "call", "buyer_id": 999_999}, "That buyer doesn't exist."),
    ({"type": "call", "new_buyer": "Daniel"}, "Pick a buyer or create one, not both."),
]


@pytest.mark.parametrize(("fields", "problem"), REFUSALS)
def test_refuses_an_entry_that_breaks_a_rule(client: TestClient, world, db, fields, problem):
    fields = dict(fields)
    drop = fields.pop("drop", [])
    body = {k: v for k, v in world.entry(**fields).items() if k not in drop}

    response = log(client, world, body)

    assert response.status_code == 422
    assert problem in response.json()["detail"]
    assert count(db, Event) == 0


def test_lists_every_problem_at_once(client: TestClient, world):
    body = {"type": "offer", "buyer_id": world.ava.id}

    detail = log(client, world, body).json()["detail"]

    assert "An offer needs both a buyer and a deal." in detail
    assert "An offer needs an amount." in detail


def test_refuses_a_negative_amount(client: TestClient, world):
    response = log(client, world, world.entry(type="offer", amount=-5))

    assert response.status_code == 422


# --- new buyers ------------------------------------------------------------------------------


def test_creates_a_new_buyer_the_shorthand_can_find(client: TestClient, world, db):
    body = world.entry(type="nda_signed", buyer_id=None, new_buyer=" Daniel Okafor ")

    response = log(client, world, body)

    assert response.status_code == 201
    assert response.json()["created_buyer"] is True
    assert response.json()["buyer"]["name"] == "Daniel Okafor"
    created = db.get(Buyer, response.json()["buyer"]["id"])
    assert created.created_by_broker_id == world.nigel.id
    for typed in ("danielokafor", "daniel"):  # the handle, or a word of the name
        preview = client.post("/api/quicklog/preview", json={"text": f"@{typed} call"}).json()
        assert preview["buyer"]["id"] == created.id


def test_refuses_to_create_a_buyer_who_exists(client: TestClient, world, db):
    body = world.entry(type="call", buyer_id=None, new_buyer="ava LINDQVIST")

    response = log(client, world, body)

    assert response.status_code == 422
    assert "already a buyer called ava LINDQVIST" in response.json()["detail"]
    assert count(db, Buyer) == 1


# --- campaigns -------------------------------------------------------------------------------


def test_a_campaign_links_the_event_and_records_one_touch(client: TestClient, world, db):
    body = world.entry(type="nda_signed", campaign_id=world.blast.id)

    first = log(client, world, body)
    log(client, world, body)

    assert db.get(Event, first.json()["event_id"]).campaign_id == world.blast.id
    assert count(db, Touch) == 1  # the same buyer reporting the same campaign counts once


def test_refuses_a_campaign_from_another_deal(client: TestClient, world, db):
    response = log(client, world, world.entry(type="call", campaign_id=world.elsewhere.id))

    assert response.status_code == 422
    assert "That campaign isn't on this deal." in response.json()["detail"]
    assert count(db, Touch) == 0
