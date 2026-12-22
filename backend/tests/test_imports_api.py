"""The imports API: preview a chat export, then import it into a deal (SPEC F0.4).

The service's rules are tested in test_chat_import.py; these tests cover what the API adds:
the base64 file, the deal by slug, the broker header, the status codes and the shapes.
"""

import base64
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.api.imports import MAX_BASE64
from dealdesk.clock import SIM_START
from dealdesk.importers.chat_export import MAX_BYTES
from dealdesk.models import Broker, Buyer, BuyerIdentity, Deal, Event, SourceDocument
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.core import BusinessModel, DealStage

CHAT = b"""\
22/12/2026, 14:05 - Dana Whitfield: Is the churn figure monthly or annual?
22/12/2026, 14:20 - Nigel: Monthly. I'll ask the seller for the cohort export.
"""


class World:
    def __init__(self, db: Session) -> None:
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        db.add(self.nigel)
        db.flush()
        self.deal = Deal(
            owner_broker_id=self.nigel.id,
            name="Bluepine Sync",
            slug="bluepine-sync",
            business_model=BusinessModel.SAAS,
            stage=DealStage.LIVE,
            asking_price=Decimal(200_000),
        )
        self.dana = Buyer(
            display_name="Dana Whitfield", created_by_broker_id=self.nigel.id, created_at=SIM_START
        )
        db.add_all([self.deal, self.dana])
        db.flush()
        db.add(
            BuyerIdentity(
                buyer_id=self.dana.id, kind=IdentityKind.NAME, value_normalised="dana whitfield"
            )
        )
        db.flush()
        self.headers = {"X-Broker-Id": str(self.nigel.id)}

    def file(self, raw: bytes = CHAT, **fields) -> dict:
        encoded = base64.b64encode(raw).decode()
        return {"filename": "WhatsApp Chat with Dana.txt", "content_base64": encoded} | fields

    def usual(self) -> list[dict]:
        return [
            {"label": "Nigel", "role": "you"},
            {"label": "Dana Whitfield", "role": "buyer", "buyer_id": self.dana.id},
        ]


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def preview(client: TestClient, world: World, body: dict):
    return client.post("/api/imports/chat/preview", json=body, headers=world.headers)


def import_(client: TestClient, world: World, body: dict):
    return client.post("/api/imports/chat", json=body, headers=world.headers)


def count(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


# --- preview ---------------------------------------------------------------------------------


def test_preview_says_what_the_import_would_do(client, world, db):
    reply = preview(client, world, world.file())
    assert reply.status_code == 200
    body = reply.json()
    assert (body["messages"], body["new_messages"], body["future_messages"]) == (2, 2, 0)
    assert body["first_at"] == "2026-12-22T14:05:00Z"
    assert body["already_imported"] is None
    assert body["senders"] == [
        {
            "label": "Dana Whitfield",
            "messages": 1,
            "is_phone": False,
            "suggested": "buyer",
            "buyer": {"id": world.dana.id, "name": "Dana Whitfield"},
        },
        {"label": "Nigel", "messages": 1, "is_phone": False, "suggested": "you", "buyer": None},
    ]
    assert count(db, SourceDocument) == 0


def test_preview_asks_the_date_order_then_reads_with_it(client, world):
    raw = b"03/04/2026, 10:00 - Dana Whitfield: hello\n"
    assert preview(client, world, world.file(raw)).json()["needs_date_order"] is True
    again = preview(client, world, world.file(raw, day_first=True)).json()
    assert again["first_at"] == "2026-04-03T10:00:00Z"


def test_preview_says_where_the_same_file_went(client, world):
    import_(client, world, world.file(deal="bluepine-sync", senders=world.usual()))
    previous = preview(client, world, world.file()).json()["already_imported"]
    assert previous == {"deal": "bluepine-sync", "uploaded_at": "2027-01-04T00:00:00Z"}


def test_preview_needs_a_broker(client, world):
    assert client.post("/api/imports/chat/preview", json=world.file()).status_code == 401


def test_a_garbled_file_is_refused(client, world):
    reply = preview(client, world, world.file() | {"content_base64": "not base64!"})
    assert reply.status_code == 422
    assert reply.json()["detail"] == "The file didn't arrive intact."


def test_the_size_limit_is_the_parsers(client, world):
    assert MAX_BASE64 == len(base64.b64encode(b"x" * MAX_BYTES))
    too_big = world.file() | {"content_base64": "A" * (MAX_BASE64 + 4)}
    assert preview(client, world, too_big).status_code == 422


# --- import ----------------------------------------------------------------------------------


def test_import_stores_and_reports(client, world, db):
    reply = import_(client, world, world.file(deal="bluepine-sync", senders=world.usual()))
    assert reply.status_code == 201
    assert reply.json() == {
        "duplicate": False,
        "messages": 2,
        "events": 2,
        "review": [],
        "new_buyer": None,
    }
    assert count(db, Event) == 2


def test_importing_the_same_file_again_says_so(client, world, db):
    body = world.file(deal="bluepine-sync", senders=world.usual())
    import_(client, world, body)
    again = import_(client, world, body).json()
    assert (again["duplicate"], again["messages"], again["events"]) == (True, 0, 0)
    assert count(db, Event) == 2


def test_import_reports_a_new_buyer_and_what_went_to_review(client, world):
    raw = CHAT.replace(b"Dana Whitfield", b"Sam") + b"05/01/2027, 10:00 - Sam: Any news?\n"
    senders = [
        {"label": "Nigel", "role": "you"},
        {"label": "Sam", "role": "new_buyer", "new_buyer_name": "Sam Okoro"},
    ]
    body = import_(client, world, world.file(raw, deal="bluepine-sync", senders=senders)).json()
    assert body["new_buyer"]["name"] == "Sam Okoro"
    assert body["review"] == ["future_messages"]
    assert (body["messages"], body["events"]) == (3, 2)


def test_import_lists_every_problem_and_writes_nothing(client, world, db):
    senders = [{"label": "Nigel", "role": "you"}, {"label": "Dana Whitfield", "role": "buyer"}]
    reply = import_(client, world, world.file(deal="bluepine-sync", senders=senders))
    assert reply.status_code == 422
    assert reply.json()["detail"] == "Pick which buyer Dana Whitfield is."
    assert count(db, SourceDocument) == 0


def test_import_needs_a_deal_that_exists(client, world):
    reply = import_(client, world, world.file(deal="nowhere", senders=world.usual()))
    assert reply.status_code == 404


def test_import_refuses_an_unknown_role(client, world):
    senders = [{"label": "Nigel", "role": "seller"}]
    reply = import_(client, world, world.file(deal="bluepine-sync", senders=senders))
    assert reply.status_code == 422
