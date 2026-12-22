"""The database itself refuses data that breaks Dealdesk's product rules.

Each test tries to save something invalid and checks the right constraint stops it.
Where useful, it also saves the valid case first, to prove the rule isn't too strict.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dealdesk.models import (
    Broker,
    Buyer,
    Campaign,
    ChecklistItem,
    ConfidencePulse,
    Deal,
    Event,
    Fact,
    Message,
    NextStep,
    Qualification,
    ReviewItem,
    SimClock,
    SourceDocument,
)
from dealdesk.models.buyer import FactKind, FactStatus, VerifiedHow
from dealdesk.models.campaign import CampaignType, ExpectedDirection, FunnelMetric
from dealdesk.models.core import BusinessModel
from dealdesk.models.events import DocumentKind, EventType, PassReason, SourceSystem
from dealdesk.models.next_steps import DismissReason, RuleId, StepStatus, Tier
from dealdesk.models.review import ReviewKind, ReviewStatus
from dealdesk.models.seller import ChecklistStatus

T0 = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)  # a fixed sim time: Monday of sim week 1


# --- helpers -------------------------------------------------------------------------------


def add_broker(db: Session) -> Broker:
    broker = Broker(name="Alex Tan", email="alex@example.test", password_hash="x")
    db.add(broker)
    db.flush()
    return broker


def add_deal(db: Session, broker: Broker, slug: str = "acme-saas") -> Deal:
    deal = Deal(
        owner_broker_id=broker.id, name="Acme SaaS", slug=slug, business_model=BusinessModel.SAAS
    )
    db.add(deal)
    db.flush()
    return deal


def add_buyer(db: Session, broker: Broker) -> Buyer:
    buyer = Buyer(display_name="Daniel", created_by_broker_id=broker.id, created_at=T0)
    db.add(buyer)
    db.flush()
    return buyer


def assert_rejected(db: Session, row: object, constraint: str) -> None:
    """Saving `row` must fail, and specifically because of `constraint`."""
    db.add(row)
    with pytest.raises(IntegrityError, match=constraint):
        db.flush()


def listing_copy(deal: Deal, broker: Broker, ended_at: datetime | None = None) -> Campaign:
    return Campaign(
        deal_id=deal.id,
        type=CampaignType.LISTING_COPY,
        name="Headline v1",
        copy_json={"headline": "92% recurring revenue"},
        hypothesis="Leading with recurring revenue lifts buyer-initiated contacts.",
        expected_metric=FunnelMetric.BUYER_INITIATED_CONTACT,
        expected_direction=ExpectedDirection.INCREASE,
        started_at=T0,
        ended_at=ended_at,
        created_by_broker_id=broker.id,
    )


# --- sim clock -----------------------------------------------------------------------------


def test_sim_clock_allows_only_one_row(db: Session) -> None:
    db.add(SimClock(id=1, current_week=0, sim_now=T0))
    db.flush()

    assert_rejected(db, SimClock(id=2, current_week=0, sim_now=T0), "ck_sim_clock_single_row")


# --- events --------------------------------------------------------------------------------


def test_event_cannot_happen_after_it_was_logged(db: Session) -> None:
    broker = add_broker(db)

    future = Event(
        occurred_at=T0 + timedelta(days=1),
        ingested_at=T0,
        broker_id=broker.id,
        type=EventType.NOTE,
    )
    assert_rejected(db, future, "ck_event_not_in_future")


def test_pass_event_needs_a_reason(db: Session) -> None:
    broker = add_broker(db)

    no_reason = Event(occurred_at=T0, ingested_at=T0, broker_id=broker.id, type=EventType.PASS)
    assert_rejected(db, no_reason, "ck_event_pass_has_reason")


def test_only_pass_events_have_a_pass_reason(db: Session) -> None:
    broker = add_broker(db)

    call_with_reason = Event(
        occurred_at=T0,
        ingested_at=T0,
        broker_id=broker.id,
        type=EventType.CALL,
        pass_reason=PassReason.VALUATION,
    )
    assert_rejected(db, call_with_reason, "ck_event_pass_has_reason")


def test_same_imported_message_cannot_be_stored_twice(db: Session) -> None:
    broker = add_broker(db)

    def imported() -> Event:
        return Event(
            occurred_at=T0,
            ingested_at=T0,
            broker_id=broker.id,
            type=EventType.MESSAGE,
            source_system=SourceSystem.EMAIL,
            external_id="<msg-001@example.test>",
        )

    # Hand-logged events have no source id, and any number of them is fine.
    db.add_all(
        [
            Event(occurred_at=T0, ingested_at=T0, broker_id=broker.id, type=EventType.NOTE),
            Event(occurred_at=T0, ingested_at=T0, broker_id=broker.id, type=EventType.NOTE),
            imported(),
        ]
    )
    db.flush()

    assert_rejected(db, imported(), "uq_event_source_system_external_id")


# --- campaigns -----------------------------------------------------------------------------


def test_only_one_active_listing_copy_per_deal(db: Session) -> None:
    broker = add_broker(db)
    deal = add_deal(db, broker)
    # Any number of ended versions plus one active version is fine.
    db.add_all([listing_copy(deal, broker, ended_at=T0), listing_copy(deal, broker)])
    db.flush()

    assert_rejected(db, listing_copy(deal, broker), "uq_campaign_one_active_listing_copy")


def test_campaign_hypothesis_cannot_be_blank(db: Session) -> None:
    broker = add_broker(db)
    deal = add_deal(db, broker)
    blank = listing_copy(deal, broker)
    blank.hypothesis = "   "

    assert_rejected(db, blank, "ck_campaign_hypothesis_required")


# --- buyers and facts ----------------------------------------------------------------------


def test_verified_fact_needs_how_when_and_who(db: Session) -> None:
    broker = add_broker(db)
    buyer = add_buyer(db, broker)

    def funds(**verification: object) -> Fact:
        return Fact(
            buyer_id=buyer.id,
            kind=FactKind.FUNDS,
            value_json={"amount": 400000},
            status=FactStatus.VERIFIED,
            logged_by_broker_id=broker.id,
            logged_at=T0,
            **verification,
        )

    verified = funds(
        verified_how=VerifiedHow.DOCUMENT, verified_at=T0, verified_by_broker_id=broker.id
    )
    db.add(verified)
    db.flush()

    assert_rejected(db, funds(), "ck_fact_verified_has_evidence")


def test_one_buyer_level_qualification_per_buyer(db: Session) -> None:
    broker = add_broker(db)
    buyer = add_buyer(db, broker)

    def buyer_level() -> Qualification:
        return Qualification(
            buyer_id=buyer.id, criteria_json={}, rules_version="qualification.v1", computed_at=T0
        )

    db.add(buyer_level())
    db.flush()

    # An empty deal_id counts as one value here (NULLS NOT DISTINCT).
    assert_rejected(db, buyer_level(), "uq_qualification_buyer_id_deal_id")


def test_tier_only_on_deal_level_qualification(db: Session) -> None:
    broker = add_broker(db)
    buyer = add_buyer(db, broker)

    tiered_without_deal = Qualification(
        buyer_id=buyer.id,
        tier=Tier.A,
        criteria_json={},
        rules_version="qualification.v1",
        computed_at=T0,
    )
    assert_rejected(db, tiered_without_deal, "ck_qualification_tier_only_per_deal")


# --- next steps ----------------------------------------------------------------------------


def test_open_next_step_is_not_proposed_twice(db: Session) -> None:
    broker = add_broker(db)
    deal = add_deal(db, broker)

    def r5(status: StepStatus = StepStatus.PROPOSED, **extra: object) -> NextStep:
        return NextStep(
            rule_id=RuleId.R5,
            rules_version="rules.v1",
            deal_id=deal.id,
            wording="3 passes on valuation in 21 days",
            status=status,
            created_at=T0,
            **extra,
        )

    # A dismissed step doesn't block a new one; R5 has no buyer, so buyer_id is empty.
    db.add_all([r5(StepStatus.DISMISSED, dismiss_reason=DismissReason.BAD_TIMING), r5()])
    db.flush()

    assert_rejected(db, r5(), "uq_next_step_one_open")


def test_dismissed_next_step_needs_a_reason(db: Session) -> None:
    broker = add_broker(db)
    deal = add_deal(db, broker)

    no_reason = NextStep(
        rule_id=RuleId.R7,
        rules_version="rules.v1",
        deal_id=deal.id,
        wording="Review copy",
        status=StepStatus.DISMISSED,
        created_at=T0,
    )
    assert_rejected(db, no_reason, "ck_next_step_dismissed_has_reason")


# --- seller side and pulses ----------------------------------------------------------------


def test_requested_checklist_item_needs_a_request_date(db: Session) -> None:
    broker = add_broker(db)
    deal = add_deal(db, broker)

    undated = ChecklistItem(
        deal_id=deal.id,
        key="pnl_24m",
        label="Accountant-prepared P&L (24 months)",
        status=ChecklistStatus.REQUESTED,
    )
    assert_rejected(db, undated, "ck_checklist_item_requested_has_date")


@pytest.mark.parametrize("score", [0, 6])
def test_confidence_pulse_is_scored_1_to_5(db: Session, score: int) -> None:
    broker = add_broker(db)
    deal = add_deal(db, broker)

    pulse = ConfidencePulse(
        broker_id=broker.id, deal_id=deal.id, sim_week=1, score=score, answered_at=T0
    )
    assert_rejected(db, pulse, "ck_confidence_pulse_score_1_to_5")


# --- imports and the review queue ------------------------------------------------------------


def add_document(db: Session, broker: Broker, deal: Deal) -> SourceDocument:
    doc = SourceDocument(
        kind=DocumentKind.CHAT,
        filename="chat.txt",
        sha256="a" * 64,
        raw=b"22/12/2026, 14:05 - Dana: hi\n",
        deal_id=deal.id,
        uploaded_by_broker_id=broker.id,
        uploaded_at=T0,
    )
    db.add(doc)
    db.flush()
    return doc


def chat_message(doc: SourceDocument, external_id: str = "m1", **fields: object) -> Message:
    return Message(
        doc_id=doc.id,
        line_ref="line 1",
        sender_label="Dana",
        sent_at=T0,
        text="hi",
        source_system=SourceSystem.CHAT_EXPORT,
        external_id=external_id,
        **fields,
    )


def test_same_imported_chat_message_cannot_be_stored_twice(db: Session) -> None:
    broker = add_broker(db)
    doc = add_document(db, broker, add_deal(db, broker))
    db.add(chat_message(doc))
    db.flush()

    assert_rejected(db, chat_message(doc), "uq_message_source_system_external_id")


def test_one_event_per_message(db: Session) -> None:
    broker = add_broker(db)
    doc = add_document(db, broker, add_deal(db, broker))
    event = Event(occurred_at=T0, ingested_at=T0, broker_id=broker.id, type=EventType.MESSAGE)
    db.add(event)
    db.flush()
    db.add(chat_message(doc, "m1", event_id=event.id))
    db.flush()

    assert_rejected(db, chat_message(doc, "m2", event_id=event.id), "uq_message_event_id")


def test_closed_review_item_says_when(db: Session) -> None:
    broker = add_broker(db)
    db.add_all(  # open, or closed with when and who: both fine
        [
            ReviewItem(kind=ReviewKind.UNMATCHED_SENDER, created_at=T0),
            ReviewItem(
                kind=ReviewKind.UNMATCHED_SENDER,
                status=ReviewStatus.DONE,
                created_at=T0,
                resolved_at=T0,
                resolved_by_broker_id=broker.id,
            ),
        ]
    )
    db.flush()

    assert_rejected(
        db,
        ReviewItem(kind=ReviewKind.UNMATCHED_SENDER, status=ReviewStatus.DONE, created_at=T0),
        "ck_review_item_resolved_when_closed",
    )


def test_closed_review_item_says_who(db: Session) -> None:
    assert_rejected(
        db,
        ReviewItem(
            kind=ReviewKind.UNMATCHED_SENDER,
            status=ReviewStatus.DISMISSED,
            created_at=T0,
            resolved_at=T0,
        ),
        "ck_review_item_resolved_by_someone",
    )


def test_open_review_item_has_no_resolution(db: Session) -> None:
    broker = add_broker(db)
    assert_rejected(
        db,
        ReviewItem(
            kind=ReviewKind.UNREADABLE_LINES,
            created_at=T0,
            resolved_at=T0,
            resolved_by_broker_id=broker.id,
        ),
        "ck_review_item_resolved_when_closed",
    )
