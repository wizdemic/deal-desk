"""Importing a chat export (SPEC F0.4, F0.6): the preview, the import, and the review queue.

The sim clock starts at Mon 4 Jan 2027, so the December 2026 chats here are in the past and a
January one is in the future. All names are fictional.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.clock import SIM_START, advance_to
from dealdesk.importers.pipeline import (
    IMPORTER_VERSION,
    CantImport,
    SenderChoice,
    dismiss,
    import_chat,
    preview_chat,
    resolve_future,
    resolve_sender,
)
from dealdesk.models import Broker, Buyer, BuyerIdentity, Deal, Event, Message, SourceDocument
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import Channel, Direction, SourceSystem
from dealdesk.models.review import ReviewItem, ReviewKind, ReviewStatus

CHAT = b"""\
22/12/2026, 14:05 - Dana Whitfield: Is the churn figure monthly or annual?
22/12/2026, 14:20 - Nigel: Monthly. I'll ask the seller for the cohort export.
23/12/2026, 09:00 - Dana Whitfield: <Media omitted>
"""


class World:
    def __init__(self, db: Session) -> None:
        self.db = db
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

    def preview(self, raw: bytes = CHAT, **kwargs):
        return preview_chat(self.db, raw, "chat.txt", self.nigel, **kwargs)

    def run(self, choices: list[SenderChoice], raw: bytes = CHAT, **kwargs):
        return import_chat(self.db, raw, "chat.txt", self.deal, self.nigel, choices, **kwargs)

    def events(self) -> list[Event]:
        return list(self.db.scalars(select(Event).order_by(Event.occurred_at)))

    def count(self, model) -> int:
        return self.db.scalar(select(func.count()).select_from(model))


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def usual(world: World) -> list[SenderChoice]:
    return [SenderChoice("Nigel", "you"), SenderChoice("Dana Whitfield", "buyer", world.dana.id)]


# --- preview --------------------------------------------------------------------------------


def test_preview_suggests_you_and_the_known_buyer_and_writes_nothing(world: World):
    preview = world.preview()
    assert (preview.messages, preview.new_messages, preview.future_messages) == (3, 3, 0)
    assert preview.first_at == datetime(2026, 12, 22, 14, 5, tzinfo=UTC)
    by_label = {s.label: s for s in preview.senders}
    assert by_label["Nigel"].suggested == "you"
    assert by_label["Dana Whitfield"].suggested == "buyer"
    assert by_label["Dana Whitfield"].buyer.id == world.dana.id
    assert world.count(SourceDocument) == world.count(Message) == world.count(Event) == 0


def test_preview_doesnt_suggest_an_unknown_sender(world: World):
    preview = world.preview(b"22/12/2026, 14:05 - +65 9123 4567: hello\n")
    (sender,) = preview.senders
    assert (sender.suggested, sender.buyer, sender.is_phone) == (None, None, True)


def test_preview_asks_the_date_order_when_the_file_cant_tell(world: World):
    raw = b"03/04/2026, 10:00 - Dana Whitfield: hello\n"
    assert world.preview(raw).needs_date_order
    assert world.preview(raw, day_first=True).messages == 1


def test_preview_counts_messages_after_the_sims_now(world: World):
    raw = CHAT + b"05/01/2027, 10:00 - Dana Whitfield: Any news?\n"
    assert world.preview(raw).future_messages == 1


# --- import ---------------------------------------------------------------------------------


def test_import_makes_one_whatsapp_message_event_per_message(world: World):
    result = world.run(usual(world))
    assert (result.duplicate, result.messages, result.events) == (False, 3, 3)
    question, reply, media = world.events()
    assert (question.direction, reply.direction) == (Direction.INBOUND, Direction.OUTBOUND)
    assert {e.buyer_id for e in world.events()} == {world.dana.id}
    assert question.channel == Channel.WHATSAPP
    assert question.occurred_at == datetime(2026, 12, 22, 14, 5, tzinfo=UTC)
    assert question.ingested_at == SIM_START
    assert question.note == "Is the churn figure monthly or annual?"
    assert question.source_system == SourceSystem.CHAT_EXPORT
    assert question.source_ref == "line 1"
    assert question.payload_json["import"]["importer_version"] == IMPORTER_VERSION
    assert (media.note, media.payload_json["attachment"]) == (None, "")
    message = world.db.scalar(select(Message).where(Message.event_id == question.id))
    assert message.external_id == question.external_id


def test_the_same_file_again_is_a_no_op(world: World):
    first = world.run(usual(world))
    again = world.run(usual(world))
    assert again.duplicate and again.doc.id == first.doc.id
    assert world.count(Event) == 3 and world.count(SourceDocument) == 1


def test_an_overlapping_export_adds_only_the_new_messages(world: World):
    world.run(usual(world))
    later = CHAT + b"24/12/2026, 10:00 - Dana Whitfield: Any news on the cohort export?\n"
    result = world.run(usual(world), later)
    assert (result.messages, result.events) == (1, 1)
    assert world.count(Event) == 4 and world.count(SourceDocument) == 2


def test_choosing_a_buyer_teaches_their_chat_name_and_phone(world: World):
    raw = b"22/12/2026, 14:05 - +65 9123 4567: hello\n"
    world.run([SenderChoice("+65 9123 4567", "buyer", world.dana.id)], raw)
    assert world.preview(raw).senders[0].buyer.id == world.dana.id  # recognised next time
    phone = world.db.scalar(select(BuyerIdentity).where(BuyerIdentity.kind == IdentityKind.PHONE))
    assert phone.value_normalised == "6591234567"


def test_a_new_buyer_is_created_from_the_preview(world: World):
    raw = b"22/12/2026, 14:05 - Sam: hello\n22/12/2026, 14:06 - Nigel: hi Sam\n"
    choices = [
        SenderChoice("Sam", "new_buyer", new_buyer_name="Sam Okoro"),
        SenderChoice("Nigel", "you"),
    ]
    result = world.run(choices, raw)
    assert result.new_buyer.display_name == "Sam Okoro"
    assert {e.buyer_id for e in world.events()} == {result.new_buyer.id}
    sam = next(s for s in world.preview(raw).senders if s.label == "Sam")
    assert sam.buyer.id == result.new_buyer.id  # recognised by "sam" as a chat name


def test_not_a_buyer_stores_messages_without_events(world: World):
    raw = CHAT + b"23/12/2026, 10:00 - Lee (seller): I'll send the export tomorrow\n"
    result = world.run(usual(world) + [SenderChoice("Lee (seller)", "skip")], raw)
    assert (result.messages, result.events) == (4, 3)


def test_group_chats_are_refused(world: World):
    raw = CHAT + b"23/12/2026, 10:00 - Ola: me too\n"
    with pytest.raises(CantImport, match="Group chats aren't supported"):
        world.run(usual(world) + [SenderChoice("Ola", "later")], raw)
    assert world.count(SourceDocument) == 0


@pytest.mark.parametrize(
    ("choices", "problem"),
    [
        ([SenderChoice("Nigel", "you")], "Say who Dana Whitfield is."),
        (
            [SenderChoice("Nigel", "you"), SenderChoice("Dana Whitfield", "you")],
            "Only one sender can be you.",
        ),
        (
            [SenderChoice("Nigel", "you"), SenderChoice("Dana Whitfield", "buyer")],
            "Pick which buyer Dana Whitfield is.",
        ),
        (
            [SenderChoice("Nigel", "you"), SenderChoice("Dana Whitfield", "new_buyer")],
            "Give Dana Whitfield a name.",
        ),
        (
            [
                SenderChoice("Nigel", "you"),
                SenderChoice("Dana Whitfield", "new_buyer", new_buyer_name="dana WHITFIELD"),
            ],
            "There's already a buyer called dana WHITFIELD: pick them instead.",
        ),
        (
            [
                SenderChoice("Nigel", "you"),
                SenderChoice("Dana Whitfield", "skip"),
                SenderChoice("Zed", "skip"),
            ],
            "Zed doesn't write in this chat.",
        ),
    ],
)
def test_answers_that_dont_fit_are_refused_and_nothing_is_written(world, choices, problem):
    with pytest.raises(CantImport) as refused:
        world.run(choices)
    assert problem in refused.value.problems
    assert world.count(SourceDocument) == 0


def test_a_file_with_no_messages_is_refused(world: World):
    with pytest.raises(CantImport, match="No messages found"):
        world.run([], b"")


# --- the review queue -----------------------------------------------------------------------


def test_decide_later_holds_back_both_sides_until_answered(world: World):
    result = world.run([SenderChoice("Nigel", "you"), SenderChoice("Dana Whitfield", "later")])
    (item,) = result.review_items
    assert item.kind == ReviewKind.UNMATCHED_SENDER
    assert item.payload_json["sender_label"] == "Dana Whitfield"
    assert (result.messages, result.events) == (3, 0)

    made = resolve_sender(world.db, item, world.nigel, SenderChoice("", "buyer", world.dana.id))
    assert made == 3
    assert {e.buyer_id for e in world.events()} == {world.dana.id}
    assert item.status == ReviewStatus.DONE and item.resolved_by_broker_id == world.nigel.id


def test_decide_later_then_not_a_buyer(world: World):
    result = world.run([SenderChoice("Nigel", "you"), SenderChoice("Dana Whitfield", "later")])
    assert (
        resolve_sender(world.db, result.review_items[0], world.nigel, SenderChoice("", "skip")) == 0
    )
    assert world.count(Event) == 0


def test_an_answered_item_cant_be_answered_again(world: World):
    result = world.run([SenderChoice("Nigel", "you"), SenderChoice("Dana Whitfield", "later")])
    item = result.review_items[0]
    resolve_sender(world.db, item, world.nigel, SenderChoice("", "skip"))
    with pytest.raises(CantImport, match="already been dealt with"):
        resolve_sender(world.db, item, world.nigel, SenderChoice("", "skip"))


def test_future_messages_wait_for_the_clock(world: World):
    raw = CHAT + b"05/01/2027, 10:00 - Dana Whitfield: Any news?\n"
    result = world.run(usual(world), raw)
    assert (result.messages, result.events) == (4, 3)
    (item,) = result.review_items
    assert item.kind == ReviewKind.FUTURE_MESSAGES

    with pytest.raises(CantImport, match="advance the clock past that first"):
        resolve_future(world.db, item, world.nigel, keep=True)
    advance_to(world.db, 1)
    assert resolve_future(world.db, item, world.nigel, keep=True) == 1
    assert world.events()[-1].note == "Any news?"


def test_future_messages_can_be_dropped(world: World):
    raw = CHAT + b"05/01/2027, 10:00 - Dana Whitfield: Any news?\n"
    item = world.run(usual(world), raw).review_items[0]
    assert resolve_future(world.db, item, world.nigel, keep=False) == 0
    assert world.count(Event) == 3 and world.count(Message) == 4


def test_unreadable_lines_go_to_review_and_can_be_dismissed(world: World):
    raw = b"Chat with Dana\n" + CHAT
    (item,) = world.run(usual(world), raw).review_items
    assert item.kind == ReviewKind.UNREADABLE_LINES
    assert item.payload_json["problems"] == ["Line 1: doesn't look like a chat message."]
    dismiss(world.db, item, world.nigel)
    assert item.status == ReviewStatus.DISMISSED
    assert (
        world.db.scalar(
            select(func.count())
            .select_from(ReviewItem)
            .where(ReviewItem.status == ReviewStatus.OPEN)
        )
        == 0
    )
