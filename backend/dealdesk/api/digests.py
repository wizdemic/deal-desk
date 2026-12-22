"""Weekly digests API: the acting broker's frozen round-ups (SPEC F2, step 6d).

A digest never changes after Advance stores it. What can change is how much arrived late:
events that happened during the digest's week but reached Dealdesk after it was made (a late
import, or a call logged on Monday about the previous Friday). Those are counted when the
digest is read and shown as a banner, "N events arrived late for this week"; the events
themselves count towards the week they arrived in.
"""

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from dealdesk.api.brokers import CurrentBroker
from dealdesk.clock import week_start
from dealdesk.db import SessionDep
from dealdesk.digest import DigestPayload
from dealdesk.models import Deal, Digest, Event

router = APIRouter(prefix="/digests", tags=["digests"])


class DigestRowOut(BaseModel):
    week: int
    created_at: datetime


class DigestOut(DigestRowOut):
    rules_version: str
    late_events: int  # happened in this week on the broker's deals, arrived after the digest
    payload: DigestPayload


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
    digest = session.scalar(
        select(Digest).where(Digest.broker_id == broker.id, Digest.sim_week == week)
    )
    if digest is None:
        raise HTTPException(404, f"There is no digest for week {week} yet.")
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
    return DigestOut(
        week=digest.sim_week,
        created_at=digest.created_at,
        rules_version=digest.rules_version,
        late_events=late,
        payload=DigestPayload.model_validate(digest.payload_json),
    )
