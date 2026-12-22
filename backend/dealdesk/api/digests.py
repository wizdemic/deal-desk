"""Weekly digests API: the acting broker's frozen round-ups (SPEC F2, steps 6d and 6e).

A digest never changes after Advance stores it. What can change is how much arrived late:
events that happened during the digest's week but reached Dealdesk after it was made (a late
import, or a call logged on Monday about the previous Friday). Those are counted when the
digest is read and shown as a banner, "N events arrived late for this week"; the events
themselves count towards the week they arrived in.

Each deal card asks the confidence pulse, "I know the next best step for this deal", scored
1-5 (SPEC S1). It's stored per broker, deal and week, and only for the latest week: a score
given weeks later would measure hindsight, not how sure the broker felt that Monday. Until
the week moves on, the broker can change their answer.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.api.brokers import CurrentBroker
from dealdesk.clock import get_clock, week_start
from dealdesk.db import SessionDep
from dealdesk.digest import DigestPayload
from dealdesk.models import Broker, ConfidencePulse, Deal, Digest, Event

router = APIRouter(prefix="/digests", tags=["digests"])


class DigestRowOut(BaseModel):
    week: int
    created_at: datetime


class DigestOut(DigestRowOut):
    rules_version: str
    late_events: int  # happened in this week on the broker's deals, arrived after the digest
    pulse_open: bool  # the latest week: the pulse can be answered or changed
    pulses: dict[str, int]  # deal slug -> score given for this week
    payload: DigestPayload


class PulseIn(BaseModel):
    score: Annotated[int, Field(ge=1, le=5)]


class PulseOut(BaseModel):
    deal_slug: str
    week: int
    score: int
    answered_at: datetime


@router.get("")
def list_digests(session: SessionDep, broker: CurrentBroker) -> list[DigestRowOut]:
    """The acting broker's digests, newest week first."""
    rows = session.execute(
        select(Digest.sim_week, Digest.created_at)
        .where(Digest.broker_id == broker.id)
        .order_by(Digest.sim_week.desc())
    ).all()
    return [DigestRowOut(week=week, created_at=at) for week, at in rows]


@router.get("/{week}")
def read_digest(week: int, session: SessionDep, broker: CurrentBroker) -> DigestOut:
    digest = _digest(session, broker, week)
    late = session.scalar(
        select(func.count())
        .select_from(Event)
        .join(Deal, Event.deal_id == Deal.id)
        .where(
            Deal.owner_broker_id == broker.id,
            Event.occurred_at >= week_start(week),
            Event.occurred_at < week_start(week + 1),
            Event.ingested_at >= digest.created_at,
        )
    )
    pulses = session.execute(
        select(Deal.slug, ConfidencePulse.score)
        .join(Deal, ConfidencePulse.deal_id == Deal.id)
        .where(ConfidencePulse.broker_id == broker.id, ConfidencePulse.sim_week == week)
    ).all()
    return DigestOut(
        week=digest.sim_week,
        created_at=digest.created_at,
        rules_version=digest.rules_version,
        late_events=late,
        pulse_open=week == get_clock(session).current_week,
        pulses=dict(pulses),
        payload=DigestPayload.model_validate(digest.payload_json),
    )


@router.put("/{week}/pulse/{slug}")
def answer_pulse(
    week: int, slug: str, body: PulseIn, session: SessionDep, broker: CurrentBroker
) -> PulseOut:
    """Score one deal card in the latest week's digest; answering again changes the score."""
    digest = _digest(session, broker, week)
    clock = get_clock(session)
    if week != clock.current_week:
        raise HTTPException(
            409, f"The pulse is only asked for the latest week ({clock.current_week})."
        )
    if slug not in {card["deal"]["slug"] for card in digest.payload_json["deals"]}:
        raise HTTPException(404, f"Your week {week} digest has no card for deal {slug!r}.")
    deal_id = session.scalar(select(Deal.id).where(Deal.slug == slug))
    pulse = session.scalar(
        select(ConfidencePulse).where(
            ConfidencePulse.broker_id == broker.id,
            ConfidencePulse.deal_id == deal_id,
            ConfidencePulse.sim_week == week,
        )
    )
    if pulse is None:
        pulse = ConfidencePulse(broker_id=broker.id, deal_id=deal_id, sim_week=week)
        session.add(pulse)
    pulse.score = body.score
    pulse.answered_at = clock.sim_now
    session.commit()
    return PulseOut(deal_slug=slug, week=week, score=pulse.score, answered_at=pulse.answered_at)


def _digest(session: Session, broker: Broker, week: int) -> Digest:
    digest = session.scalar(
        select(Digest).where(Digest.broker_id == broker.id, Digest.sim_week == week)
    )
    if digest is None:
        raise HTTPException(404, f"There is no digest for week {week} yet.")
    return digest
