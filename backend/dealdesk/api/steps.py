"""Next steps API: list the suggested steps and act on them (SPEC F2, step 6c).

Reading the list runs the sync first (dealdesk/steps.py) and commits it, so what the broker
sees reflects everything logged up to now: a reply logged a moment ago has already closed its
R1 step. The sync writes nothing when nothing has changed.

A broker moves a step with PUT: accept it, mark it done, dismiss it with a reason, or snooze
it until a sim date. Done, dismissed and resolved steps are closed for good; if the trigger
fires again from something new, the sync proposes a fresh step instead.

Before copying a draft, the broker can put it in their own words (PUT .../draft, "my voice",
SPEC F0.9). The suggestion stays alongside, so they can always go back to it.
"""

from datetime import UTC, date, datetime, time
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from dealdesk.api.brokers import CurrentBroker
from dealdesk.clock import sim_now
from dealdesk.db import SessionDep
from dealdesk.models import Buyer, Deal, Event, NextStep
from dealdesk.models.next_steps import DismissReason, RuleId, StepStatus
from dealdesk.steps import OPEN, sync

router = APIRouter(prefix="/steps", tags=["steps"])

# What a broker can move an open step to. `resolved` is only ever set by the sync.
MOVES: dict[StepStatus, frozenset[StepStatus]] = {
    StepStatus.PROPOSED: frozenset(
        {StepStatus.ACCEPTED, StepStatus.DONE, StepStatus.DISMISSED, StepStatus.SNOOZED}
    ),
    StepStatus.ACCEPTED: frozenset(
        {StepStatus.PROPOSED, StepStatus.DONE, StepStatus.DISMISSED, StepStatus.SNOOZED}
    ),
    StepStatus.SNOOZED: frozenset(
        {StepStatus.PROPOSED, StepStatus.ACCEPTED, StepStatus.DONE, StepStatus.DISMISSED}
    ),
}

# Open steps in the order a broker works through them: what they've taken on, then what's
# new, then what they've put off.
_STATUS_ORDER = {StepStatus.ACCEPTED: 0, StepStatus.PROPOSED: 1, StepStatus.SNOOZED: 2}


class DealRef(BaseModel):
    slug: str
    name: str


class BuyerRef(BaseModel):
    id: int
    name: str


class EvidenceOut(BaseModel):
    kind: Literal["event", "checklist_item", "seller_blocker", "touch"]
    id: int


class StepOut(BaseModel):
    id: int
    rule_id: RuleId
    rules_version: str
    deal: DealRef
    buyer: BuyerRef | None
    wording: str
    draft: str | None  # the suggestion, from the template
    draft_edited: str | None  # the broker's own version, when they've saved one
    draft_edited_at: datetime | None
    evidence: list[EvidenceOut]
    status: StepStatus
    dismiss_reason: DismissReason | None
    snooze_until: datetime | None
    since: datetime | None  # when the oldest event behind it happened, e.g. the wait's start
    created_at: datetime  # when Dealdesk proposed it (the next sync after it began)
    status_changed_at: datetime | None


class StepIn(BaseModel):
    status: Literal["proposed", "accepted", "done", "dismissed", "snoozed"]
    dismiss_reason: DismissReason | None = None
    snooze_until: date | None = None  # the step comes back at 00:00 (sim time) that day

    @model_validator(mode="after")
    def details_fit_the_status(self) -> Self:
        if (self.status == "dismissed") != (self.dismiss_reason is not None):
            raise ValueError("Give a dismiss_reason when dismissing a step, and only then.")
        if (self.status == "snoozed") != (self.snooze_until is not None):
            raise ValueError("Give a snooze_until date when snoozing a step, and only then.")
        return self


class DraftIn(BaseModel):
    # None, blank, or the suggestion itself: go back to the suggestion.
    text: Annotated[str | None, Field(max_length=10_000)] = None


@router.get("")
def list_steps(
    session: SessionDep,
    broker: CurrentBroker,
    scope: Annotated[Literal["mine", "firm"], Query()] = "mine",
    deal: Annotated[str | None, Query(description="One deal's steps, whoever owns it.")] = None,
    closed: Annotated[bool, Query(description="Include done, dismissed and resolved.")] = False,
) -> list[StepOut]:
    """Open steps on the acting broker's deals (or the firm's, or one deal's): accepted
    first, then proposed, then snoozed, oldest first within each."""
    sync(session)
    session.commit()

    query = select(NextStep).join(Deal, NextStep.deal_id == Deal.id)
    if deal is not None:
        query = query.where(Deal.slug == deal)
    elif scope == "mine":
        query = query.where(Deal.owner_broker_id == broker.id)
    if not closed:
        query = query.where(NextStep.status.in_(OPEN))
    order = case(_STATUS_ORDER, value=NextStep.status, else_=3)
    found = session.scalars(query.order_by(order, NextStep.created_at, NextStep.id)).all()
    return _out(session, found)


@router.put("/{step_id}")
def move_step(step_id: int, body: StepIn, session: SessionDep) -> StepOut:
    """Accept, finish, dismiss, snooze or wake a step, now (sim time)."""
    step = session.get(NextStep, step_id)
    if step is None:
        raise HTTPException(404, f"There is no next step {step_id}.")
    if step.status not in MOVES:
        raise HTTPException(409, f"This step is already {step.status.value}.")
    new = StepStatus(body.status)
    if new is not step.status and new not in MOVES[step.status]:
        raise HTTPException(409, f"A {step.status.value} step can't become {new.value}.")
    now = sim_now(session)
    until = None
    if body.snooze_until is not None:
        until = datetime.combine(body.snooze_until, time(), UTC)
        if until <= now:
            raise HTTPException(422, "Snooze until a date after today (sim time).")

    # Every check is done before anything changes.
    if new is not step.status:
        step.status = new
        step.status_changed_at = now
    step.snooze_until = until  # snoozing a snoozed step again just moves the date
    step.dismiss_reason = body.dismiss_reason
    session.commit()
    return _out(session, [step])[0]


@router.put("/{step_id}/draft")
def edit_draft(step_id: int, body: DraftIn, session: SessionDep) -> StepOut:
    """Keep the broker's own wording for an open step's draft, or drop it."""
    step = session.get(NextStep, step_id)
    if step is None:
        raise HTTPException(404, f"There is no next step {step_id}.")
    if step.draft is None:
        raise HTTPException(409, "This step suggests no message, so there's no draft to edit.")
    if step.status not in MOVES:
        raise HTTPException(409, f"This step is already {step.status.value}.")
    text = (body.text or "").strip()
    if text and text != step.draft:
        step.draft_edited, step.draft_edited_at = text, sim_now(session)
    else:
        step.draft_edited, step.draft_edited_at = None, None
    session.commit()
    return _out(session, [step])[0]


def _out(session: Session, steps: list[NextStep]) -> list[StepOut]:
    deals = {
        d.id: d
        for d in session.scalars(select(Deal).where(Deal.id.in_({s.deal_id for s in steps})))
    }
    buyer_ids = {s.buyer_id for s in steps if s.buyer_id is not None}
    buyers = dict(
        session.execute(select(Buyer.id, Buyer.display_name).where(Buyer.id.in_(buyer_ids))).all()
    )
    event_ids = {e["id"] for s in steps for e in s.evidence_json if e["kind"] == "event"}
    happened = dict(
        session.execute(select(Event.id, Event.occurred_at).where(Event.id.in_(event_ids))).all()
    )
    return [
        StepOut(
            id=s.id,
            rule_id=s.rule_id,
            rules_version=s.rules_version,
            deal=DealRef(slug=deals[s.deal_id].slug, name=deals[s.deal_id].name),
            buyer=BuyerRef(id=s.buyer_id, name=buyers[s.buyer_id]) if s.buyer_id else None,
            wording=s.wording,
            draft=s.draft,
            draft_edited=s.draft_edited,
            draft_edited_at=s.draft_edited_at,
            evidence=[EvidenceOut(**e) for e in s.evidence_json],
            status=s.status,
            dismiss_reason=s.dismiss_reason,
            snooze_until=s.snooze_until,
            since=min(
                (happened[e["id"]] for e in s.evidence_json if e["kind"] == "event"),
                default=None,
            ),
            created_at=s.created_at,
            status_changed_at=s.status_changed_at,
        )
        for s in steps
    ]
