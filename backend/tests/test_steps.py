"""Next steps from the rules: creation, dedupe, closing on their own, and broker actions (6c)."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.clock import get_clock, week_start
from dealdesk.models import Broker, Buyer, Deal, Event, NextStep
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import Direction, EventType
from dealdesk.models.next_steps import RuleId, StepStatus
from dealdesk.steps import sync

NOW = week_start(3)  # Monday 2027-01-18, the clock after week 2


class World:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.nigel = Broker(name="Nigel Ang", email="nigel@dealdesk.test", password_hash="!")
        self.alex = Broker(name="Alex Tan", email="alex@dealdesk.test", password_hash="!")
        db.add_all([self.nigel, self.alex])
        db.flush()
        self.deal = self._deal("Bluepine Sync", "bluepine-sync", self.nigel)
        self.other_deal = self._deal("Mosswick SEO Studio", "mosswick-seo-studio", self.alex)
        self.ava = Buyer(
            display_name="Ava Lindqvist", created_by_broker_id=self.nigel.id, created_at=NOW
        )
        db.add(self.ava)
        db.flush()
        self.set_now(NOW)

    def _deal(self, name: str, slug: str, owner: Broker) -> Deal:
        deal = Deal(
            owner_broker_id=owner.id,
            name=name,
            slug=slug,
            business_model=BusinessModel.SAAS,
            stage=DealStage.LIVE,
            asking_price=Decimal("250000.00"),
            profile_json={},
        )
        self.db.add(deal)
        self.db.flush()
        return deal

    def set_now(self, now: datetime) -> None:
        get_clock(self.db).sim_now = now
        self.db.flush()

    def log(
        self,
        at: datetime,
        type: EventType,
        direction: Direction,
        deal: Deal | None = None,
        note: str | None = None,
    ) -> Event:
        event = Event(
            occurred_at=at,
            ingested_at=at,
            broker_id=self.nigel.id,
            deal_id=(deal or self.deal).id,
            buyer_id=self.ava.id,
            type=type,
            direction=direction,
            note=note,
            payload_json={},
        )
        self.db.add(event)
        self.db.flush()
        return event

    def ask(self, at: datetime, note: str = "What's the churn?") -> Event:
        return self.log(at, EventType.MESSAGE, Direction.INBOUND, note=note)

    def reply(self, at: datetime) -> Event:
        return self.log(at, EventType.MESSAGE, Direction.OUTBOUND)

    def steps(self) -> list[NextStep]:
        return list(self.db.scalars(select(NextStep).order_by(NextStep.id)))


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def get_steps(client: TestClient, broker: Broker, **params: object) -> list[dict]:
    response = client.get("/api/steps", params=params, headers={"X-Broker-Id": str(broker.id)})
    assert response.status_code == 200, response.text
    return response.json()


def put(client: TestClient, step_id: int, **body: object):
    return client.put(f"/api/steps/{step_id}", json=body)


# --- the sync -----------------------------------------------------------------------------------


def test_an_unanswered_message_becomes_one_proposed_step(world, db):
    asked = world.ask(NOW - timedelta(hours=60))
    assert sync(db) == {"created": 1}
    [step] = world.steps()
    assert (step.rule_id, step.deal_id, step.buyer_id) == (RuleId.R1, world.deal.id, world.ava.id)
    assert step.status is StepStatus.PROPOSED
    assert step.rules_version == "rules.v1"
    assert step.wording == "Ava Lindqvist messaged 60 hours ago and hasn't had a reply"
    assert "> What's the churn?" in step.draft
    assert step.draft.endswith("Best,\nNigel")  # signed by the deal's owner
    assert step.evidence_json == [{"kind": "event", "id": asked.id}]
    assert step.created_at == NOW

    assert sync(db) == {}  # nothing changed, nothing written
    assert len(world.steps()) == 1


def test_an_open_step_is_refreshed_as_time_passes(world, db):
    world.ask(NOW - timedelta(hours=60))
    sync(db)
    world.set_now(NOW + timedelta(days=7))
    assert sync(db) == {"refreshed": 1}
    [step] = world.steps()
    assert step.wording == "Ava Lindqvist messaged 9 days ago and hasn't had a reply"
    assert step.created_at == NOW  # still the same step


def test_a_reply_resolves_a_proposed_step_and_finishes_an_accepted_one(world, db):
    world.ask(NOW - timedelta(hours=60))
    world.log(NOW - timedelta(hours=60), EventType.MESSAGE, Direction.INBOUND, world.other_deal)
    sync(db)
    on_deal, on_other = world.steps()
    on_other.status = StepStatus.ACCEPTED

    world.reply(NOW - timedelta(hours=1))
    world.log(NOW - timedelta(hours=1), EventType.CALL, Direction.OUTBOUND, world.other_deal)
    assert sync(db) == {"resolved": 1, "done": 1}
    assert (on_deal.status, on_deal.status_changed_at) == (StepStatus.RESOLVED, NOW)
    assert on_other.status is StepStatus.DONE


def test_a_dismissed_step_stays_away_until_something_new_happens(world, db):
    world.ask(NOW - timedelta(hours=60))
    sync(db)
    [first] = world.steps()
    first.status, first.dismiss_reason = StepStatus.DISMISSED, "already_done"

    world.set_now(NOW + timedelta(days=1))
    assert sync(db) == {}  # the same unanswered message: no second step

    world.ask(NOW + timedelta(hours=1), note="Any update?")
    assert sync(db) == {"created": 1}
    second = world.steps()[1]
    assert second.status is StepStatus.PROPOSED
    assert len(second.evidence_json) == 2  # both messages are still waiting


def test_a_resolved_step_does_not_block_a_new_one(world, db):
    world.ask(NOW - timedelta(days=5))
    sync(db)
    world.reply(NOW - timedelta(days=4))
    assert sync(db) == {"resolved": 1}
    world.ask(NOW - timedelta(days=3), note="Following up")
    assert sync(db) == {"created": 1}


def test_a_snoozed_step_wakes_up_on_its_date(world, db):
    world.ask(NOW - timedelta(hours=60))
    sync(db)
    [step] = world.steps()
    step.status, step.snooze_until = StepStatus.SNOOZED, NOW + timedelta(days=3)

    world.set_now(NOW + timedelta(days=2))
    assert sync(db) == {"refreshed": 1}
    assert step.status is StepStatus.SNOOZED

    world.set_now(NOW + timedelta(days=3))
    assert sync(db) == {"woken": 1, "refreshed": 1}
    assert (step.status, step.snooze_until) == (StepStatus.PROPOSED, None)


def test_closed_deals_get_no_steps_and_their_open_steps_resolve(world, db):
    world.ask(NOW - timedelta(hours=60))
    sync(db)
    world.deal.stage = DealStage.WITHDRAWN
    assert sync(db) == {"resolved": 1}


# --- GET /api/steps -----------------------------------------------------------------------------


def test_the_list_syncs_first_and_shows_my_deals_by_default(client, world):
    world.ask(NOW - timedelta(hours=60))
    world.log(NOW - timedelta(hours=60), EventType.MESSAGE, Direction.INBOUND, world.other_deal)

    [mine] = get_steps(client, world.nigel)
    assert mine["rule_id"] == "R1"
    assert mine["deal"] == {"slug": "bluepine-sync", "name": "Bluepine Sync"}
    assert mine["buyer"] == {"id": world.ava.id, "name": "Ava Lindqvist"}
    assert mine["status"] == "proposed"
    assert mine["evidence"][0]["kind"] == "event"
    assert mine["since"] == "2027-01-15T12:00:00Z"  # when Ava asked, not when the step began

    assert len(get_steps(client, world.nigel, scope="firm")) == 2
    [theirs] = get_steps(client, world.nigel, deal="mosswick-seo-studio")
    assert theirs["deal"]["slug"] == "mosswick-seo-studio"


def test_the_list_orders_accepted_then_proposed_then_snoozed_and_hides_closed(client, world, db):
    for days_ago in (5, 4, 3):  # three deals' worth of R1, oldest first
        deal = world._deal(f"Deal {days_ago}", f"deal-{days_ago}", world.nigel)
        world.log(NOW - timedelta(days=days_ago), EventType.MESSAGE, Direction.INBOUND, deal)
    world.ask(NOW - timedelta(days=6))
    sync(db)
    first, second, third, fourth = world.steps()
    third.status = StepStatus.ACCEPTED
    first.status, first.snooze_until = StepStatus.SNOOZED, NOW + timedelta(days=1)
    fourth.status, fourth.dismiss_reason = StepStatus.DISMISSED, "not_relevant"

    listed = [s["id"] for s in get_steps(client, world.nigel)]
    assert listed == [third.id, second.id, first.id]
    assert fourth.id in [s["id"] for s in get_steps(client, world.nigel, closed=True)]


# --- PUT /api/steps/{id} ------------------------------------------------------------------------


@pytest.fixture
def step(world: World, db: Session) -> NextStep:
    world.ask(NOW - timedelta(hours=60))
    sync(db)
    return world.steps()[0]


def test_accept_then_done(client, step):
    body = put(client, step.id, status="accepted").json()
    assert (body["status"], body["status_changed_at"][:10]) == ("accepted", "2027-01-18")
    assert put(client, step.id, status="done").json()["status"] == "done"
    assert put(client, step.id, status="proposed").status_code == 409  # closed for good


def test_dismiss_needs_a_reason_and_keeps_it(client, step):
    assert put(client, step.id, status="dismissed").status_code == 422
    assert put(client, step.id, status="accepted", dismiss_reason="bad_timing").status_code == 422
    body = put(client, step.id, status="dismissed", dismiss_reason="wrong_data").json()
    assert (body["status"], body["dismiss_reason"]) == ("dismissed", "wrong_data")


def test_snooze_needs_a_future_date_and_can_be_moved_or_ended(client, step):
    assert put(client, step.id, status="snoozed").status_code == 422
    assert put(client, step.id, status="snoozed", snooze_until="2027-01-18").status_code == 422
    body = put(client, step.id, status="snoozed", snooze_until="2027-01-20").json()
    assert (body["status"], body["snooze_until"]) == ("snoozed", "2027-01-20T00:00:00Z")
    body = put(client, step.id, status="snoozed", snooze_until="2027-01-25").json()
    assert body["snooze_until"] == "2027-01-25T00:00:00Z"
    body = put(client, step.id, status="proposed").json()  # wake it early
    assert (body["status"], body["snooze_until"]) == ("proposed", None)


def test_a_rejected_change_leaves_the_step_as_it_was(client, step, db):
    put(client, step.id, status="snoozed", snooze_until="2027-01-01")
    db.refresh(step)
    assert (step.status, step.snooze_until) == (StepStatus.PROPOSED, None)


def test_resolved_cannot_be_set_by_hand_and_unknown_steps_are_404(client, step):
    assert put(client, step.id, status="resolved").status_code == 422
    assert put(client, 999_999, status="accepted").status_code == 404


# --- the broker's own words ---------------------------------------------------------------------


def put_draft(client: TestClient, step_id: int, text: str | None):
    return client.put(f"/api/steps/{step_id}/draft", json={"text": text})


def test_an_edited_draft_is_kept_apart_and_survives_a_refresh(client, step, world, db):
    body = put_draft(client, step.id, "  Hi Ava, churn is 2% a month.\n\nNigel  ").json()
    assert body["draft_edited"] == "Hi Ava, churn is 2% a month.\n\nNigel"  # trimmed
    assert body["draft_edited_at"].startswith("2027-01-18")
    assert body["draft"].startswith("Hi Ava,\n\nThanks for your message")  # suggestion kept

    world.set_now(NOW + timedelta(days=7))
    assert sync(db) == {"refreshed": 1}  # the wording's hours moved on...
    assert step.draft_edited == "Hi Ava, churn is 2% a month.\n\nNigel"  # ...the edit didn't


def test_going_back_to_the_suggestion(client, step):
    put_draft(client, step.id, "My words")
    for back in (None, "   ", step.draft):  # nothing, blank, or the suggestion itself
        body = put_draft(client, step.id, back).json()
        assert (body["draft_edited"], body["draft_edited_at"]) == (None, None)
        put_draft(client, step.id, "My words")


def test_drafts_can_only_be_edited_on_open_steps_that_have_one(client, step, world, db):
    put(client, step.id, status="done")
    assert put_draft(client, step.id, "Too late").status_code == 409
    assert put_draft(client, 999_999, "x").status_code == 404
    assert put_draft(client, step.id, "x" * 10_001).status_code == 422
