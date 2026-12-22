"""The review queue API: list what imports couldn't settle, and answer it (SPEC F0.6).

Items are made by importing chats through the service, as the import endpoint would; the
answers' rules are tested in test_chat_import.py.
"""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.clock import SIM_START, advance_to
from dealdesk.importers.pipeline import SenderChoice, import_chat
from dealdesk.models import Broker, Buyer, BuyerIdentity, Deal, Event, ReviewItem
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.core import BusinessModel, DealStage

CHAT = b"""\
22/12/2026, 14:05 - +65 9123 4567: Is the churn figure monthly or annual?
22/12/2026, 14:20 - Nigel: Monthly. I'll ask the seller for the cohort export.
"""


class World:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        self.priya = Broker(name="Priya", email="priya@dealdesk.test", password_hash="!")
        db.add_all([self.nigel, self.priya])
        db.flush()
        self.deal, self.theirs = (
            Deal(
                owner_broker_id=owner.id,
                name=name,
                slug=slug,
                business_model=BusinessModel.SAAS,
                stage=DealStage.LIVE,
                asking_price=Decimal(200_000),
            )
            for owner, name, slug in (
                (self.nigel, "Bluepine Sync", "bluepine-sync"),
                (self.priya, "Larkfield Box", "larkfield-box"),
            )
        )
        self.dana = Buyer(
            display_name="Dana Whitfield", created_by_broker_id=self.nigel.id, created_at=SIM_START
        )
        db.add_all([self.deal, self.theirs, self.dana])
        db.flush()
        db.add(
            BuyerIdentity(
                buyer_id=self.dana.id, kind=IdentityKind.NAME, value_normalised="dana whitfield"
            )
        )
        db.flush()
        self.headers = {"X-Broker-Id": str(self.nigel.id)}

    def later(self, raw: bytes = CHAT, deal: Deal | None = None) -> list[ReviewItem]:
        """Import a chat, leaving its buyer for later."""
        choices = [SenderChoice("Nigel", "you"), SenderChoice("+65 9123 4567", "later")]
        result = import_chat(self.db, raw, "chat.txt", deal or self.deal, self.nigel, choices)
        return result.review_items


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def get(client: TestClient, world: World, path: str):
    return client.get(f"/api/review{path}", headers=world.headers)


def post(client: TestClient, world: World, path: str, body: dict | None = None):
    return client.post(f"/api/review{path}", json=body, headers=world.headers)


# --- listing ---------------------------------------------------------------------------------


def test_an_unmatched_sender_comes_with_their_messages(client, world):
    (item,) = world.later()
    (out,) = get(client, world, "").json()
    assert out["id"] == item.id
    assert out["kind"] == "unmatched_sender"
    assert out["deal"] == {"slug": "bluepine-sync", "name": "Bluepine Sync"}
    assert (out["filename"], out["sender_label"], out["is_phone"]) == (
        "chat.txt",
        "+65 9123 4567",
        True,
    )
    assert out["messages"] == 1
    assert out["sample"] == [
        {
            "sender": "+65 9123 4567",
            "sent_at": "2026-12-22T14:05:00Z",
            "text": "Is the churn figure monthly or annual?",
            "attachment": None,
        }
    ]
    assert (out["buyer"], out["latest_at"], out["problems"]) == (None, None, [])


def test_future_messages_say_how_far_the_clock_must_go(client, world):
    raw = CHAT + b"05/01/2027, 10:00 - +65 9123 4567: Any news?\n"
    world.later(raw)
    future = next(o for o in get(client, world, "").json() if o["kind"] == "future_messages")
    assert (future["messages"], future["latest_at"]) == (1, "2027-01-05T10:00:00Z")
    assert future["buyer"] is None  # not until the sender is answered


def test_unreadable_lines_come_with_their_problems(client, world):
    world.later(b"Chat with Dana\n" + CHAT)
    unreadable = next(o for o in get(client, world, "").json() if o["kind"] == "unreadable_lines")
    assert unreadable["problems"] == ["Line 1: doesn't look like a chat message."]
    assert (unreadable["messages"], unreadable["sample"]) == (0, [])


def test_mine_firm_and_one_deal(client, world):
    world.later()
    world.later(CHAT + b"23/12/2026, 09:00 - Nigel: Any thoughts?\n", world.theirs)
    assert len(get(client, world, "").json()) == 1
    assert len(get(client, world, "?scope=firm").json()) == 2
    assert [o["deal"]["slug"] for o in get(client, world, "?deal=larkfield-box").json()] == [
        "larkfield-box"
    ]
    assert get(client, world, "/count").json() == {"open": 1}
    assert get(client, world, "/count?scope=firm").json() == {"open": 2}


# --- answering -------------------------------------------------------------------------------


def test_answering_a_sender_makes_the_events(client, world, db):
    (item,) = world.later()
    reply = post(client, world, f"/{item.id}/sender", {"role": "buyer", "buyer_id": world.dana.id})
    assert reply.json() == {"events": 2}
    assert db.scalar(select(func.count()).select_from(Event)) == 2
    assert get(client, world, "/count").json() == {"open": 0}


def test_a_sender_answer_that_doesnt_fit_is_a_422(client, world):
    (item,) = world.later()
    reply = post(
        client,
        world,
        f"/{item.id}/sender",
        {"role": "new_buyer", "new_buyer_name": "dana whitfield"},
    )
    assert reply.status_code == 422
    assert (
        reply.json()["detail"]
        == "There's already a buyer called dana whitfield: pick them instead."
    )


def test_keeping_future_messages_waits_for_the_clock(client, world, db):
    raw = CHAT + b"05/01/2027, 10:00 - +65 9123 4567: Any news?\n"
    sender, future = world.later(raw)
    post(client, world, f"/{sender.id}/sender", {"role": "buyer", "buyer_id": world.dana.id})
    assert post(client, world, f"/{future.id}/future", {"keep": True}).status_code == 422
    advance_to(db, 1)
    assert post(client, world, f"/{future.id}/future", {"keep": True}).json() == {"events": 1}


def test_dismiss(client, world):
    (item,) = world.later()
    assert post(client, world, f"/{item.id}/dismiss").json() == {"events": 0}
    assert get(client, world, "").json() == []


def test_a_closed_item_or_the_wrong_answer_is_a_409(client, world):
    (item,) = world.later()
    assert post(client, world, f"/{item.id}/future", {"keep": False}).status_code == 409
    post(client, world, f"/{item.id}/dismiss")
    reply = post(client, world, f"/{item.id}/sender", {"role": "skip"})
    assert reply.status_code == 409
    assert reply.json()["detail"] == "This item is already dismissed."


def test_an_unknown_item_is_a_404(client, world):
    assert post(client, world, "/999999/dismiss").status_code == 404
