"""Advancing the simulation: move the clock, then apply the scripted changes now due (F0.2).

Each timeline item becomes ordinary rows (an event, a campaign, a checklist update, a stage
change) through the same models and constraints as everything else. One advance is one unit
of work: if any item fails, the caller rolls back and neither the clock nor the world moves.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from dealdesk.clock import advance_to, get_clock
from dealdesk.digest import generate as generate_digests
from dealdesk.models import (
    Campaign,
    ChecklistItem,
    Deal,
    DealStageChange,
    Event,
    SellerRequest,
    SimClock,
    SimTimelineItem,
    Touch,
)
from dealdesk.models.campaign import CampaignType, ExpectedDirection, FunnelMetric, TouchKind
from dealdesk.models.core import DealStage
from dealdesk.models.events import Channel, Direction, EventType, PassReason, SourceSystem
from dealdesk.models.seller import ChecklistStatus
from dealdesk.models.simulation import TimelineKind
from dealdesk.steps import sync as sync_steps


class TimelineError(ValueError):
    """A scripted item can't be applied, for example because it refers to something missing."""


@dataclass
class AdvanceResult:
    clock: SimClock
    released: Counter[str] = field(default_factory=Counter)  # timeline kind -> items applied
    steps: Counter[str] = field(default_factory=Counter)  # next steps created, resolved...
    digests: int = 0  # weekly digests frozen, one per broker per week


def advance_week(session: Session, week: int) -> AdvanceResult:
    """Advance the clock to `week` one week at a time. After each week: apply the scripted
    items due before the new 'now', bring the next steps up to date, and freeze every
    broker's digest for the week that just ended (F2).

    Going a week at a time means jumping from week 2 to 5 still gives weeks 3 and 4 their
    own digests, each built from what had arrived by then.
    """
    clock = get_clock(session, for_update=True)
    if week <= clock.current_week:
        advance_to(session, week)  # refuses, with the clock's own explanation
    result = AdvanceResult(clock=clock)
    for w in range(clock.current_week + 1, week + 1):
        advance_to(session, w)
        result.released += release_due(session, clock.sim_now)
        result.steps += sync_steps(session)
        result.digests += generate_digests(session, w, clock.sim_now)
    return result


def release_due(session: Session, until: datetime) -> Counter[str]:
    """Apply every unreleased item due before `until`, oldest first; count them by kind.

    `until` is the sim time now: the clock's new time after an advance, or the start of
    week 1 when the seed loads its history.
    """
    released: Counter[str] = Counter()
    due = session.scalars(
        select(SimTimelineItem)
        .where(SimTimelineItem.released_at.is_(None), SimTimelineItem.release_at < until)
        .order_by(SimTimelineItem.release_at, SimTimelineItem.id)
    ).all()
    for item in due:
        _APPLY[item.kind](session, item)
        item.released_at = until
        released[item.kind.value] += 1
    session.flush()
    return released


# --- one function per kind of scripted change ------------------------------------------------


def _apply_event(session: Session, item: SimTimelineItem) -> None:
    p = item.payload_json
    session.add(
        Event(
            occurred_at=datetime.fromisoformat(p["occurred_at"]),
            ingested_at=item.release_at,  # when it reached Dealdesk; later than occurred_at if late
            broker_id=p["broker_id"],
            deal_id=p.get("deal_id"),
            buyer_id=p.get("buyer_id"),
            type=EventType(p["type"]),
            channel=_optional(Channel, p.get("channel")),
            direction=_optional(Direction, p.get("direction")),
            payload_json=p.get("details", {}),
            note=p.get("note"),
            pass_reason=_optional(PassReason, p.get("pass_reason")),
            # Unique per timeline item, so the database itself refuses a second release.
            source_system=SourceSystem.SEED,
            external_id=f"timeline-{item.id}",
        )
    )


def _apply_campaign_start(session: Session, item: SimTimelineItem) -> None:
    p = item.payload_json
    campaign_type = CampaignType(p["type"])
    if campaign_type is CampaignType.LISTING_COPY:
        # A new copy version replaces the active one (only one is active per deal).
        current = session.scalar(
            select(Campaign).where(
                Campaign.deal_id == p["deal_id"],
                Campaign.type == CampaignType.LISTING_COPY,
                Campaign.ended_at.is_(None),
            )
        )
        if current is not None:
            current.ended_at = item.release_at
            session.flush()  # end the old version before the new one is inserted
    campaign = Campaign(
        deal_id=p["deal_id"],
        type=campaign_type,
        name=p["name"],
        copy_json=p.get("copy"),
        segment_json=p.get("segment"),
        hypothesis=p["hypothesis"],
        expected_metric=FunnelMetric(p["expected_metric"]),
        expected_direction=ExpectedDirection(p["expected_direction"]),
        started_at=item.release_at,
        ended_at=item.release_at if p.get("one_off") else None,  # e.g. an email blast
        created_by_broker_id=p["created_by_broker_id"],
    )
    session.add(campaign)
    session.flush()  # gives the campaign its id for the touches below
    for buyer_id in p.get("recipient_buyer_ids", []):
        session.add(
            Touch(
                campaign_id=campaign.id, buyer_id=buyer_id, kind=TouchKind.SENT, at=item.release_at
            )
        )


def _apply_campaign_end(session: Session, item: SimTimelineItem) -> None:
    p = item.payload_json
    campaign = _exactly_one(
        session,
        select(Campaign).where(
            Campaign.deal_id == p["deal_id"],
            Campaign.name == p["name"],
            Campaign.ended_at.is_(None),
        ),
        f"active campaign {p['name']!r} on deal {p['deal_id']}",
    )
    campaign.ended_at = item.release_at


def _apply_checklist_update(session: Session, item: SimTimelineItem) -> None:
    p = item.payload_json
    status = ChecklistStatus(p["status"])
    if status.date_field is None:
        raise TimelineError(f"Timeline item {item.id}: can't move a checklist item to {status}.")
    checklist_item = _exactly_one(
        session,
        select(ChecklistItem).where(
            ChecklistItem.deal_id == p["deal_id"], ChecklistItem.key == p["key"]
        ),
        f"checklist item {p['key']!r} on deal {p['deal_id']}",
    )
    # The script only moves items forward. A broker may have moved this one further by hand
    # already (6a); their status and dates stand.
    if status.rank <= checklist_item.status.rank:
        return
    checklist_item.status = status
    setattr(checklist_item, status.date_field, item.release_at)
    if status is ChecklistStatus.REQUESTED and p.get("for_buyer_ids"):
        owner_id = session.get_one(Deal, p["deal_id"]).owner_broker_id
        for buyer_id in p["for_buyer_ids"]:
            session.add(
                SellerRequest(
                    buyer_id=buyer_id,
                    checklist_item_id=checklist_item.id,
                    requested_at=item.release_at,
                    logged_by_broker_id=owner_id,  # the deal's broker asked the seller
                )
            )


def _apply_stage_change(session: Session, item: SimTimelineItem) -> None:
    p = item.payload_json
    deal = session.get(Deal, p["deal_id"])
    if deal is None:
        raise TimelineError(f"Timeline item {item.id}: deal {p['deal_id']} doesn't exist.")
    to_stage = DealStage(p["to_stage"])
    session.add(
        DealStageChange(
            deal_id=deal.id,
            from_stage=deal.stage,
            to_stage=to_stage,
            at=item.release_at,
            by_broker_id=p["by_broker_id"],
        )
    )
    deal.stage = to_stage


_APPLY: dict[TimelineKind, Callable[[Session, SimTimelineItem], None]] = {
    TimelineKind.EVENT: _apply_event,
    TimelineKind.CAMPAIGN_START: _apply_campaign_start,
    TimelineKind.CAMPAIGN_END: _apply_campaign_end,
    TimelineKind.CHECKLIST_UPDATE: _apply_checklist_update,
    TimelineKind.STAGE_CHANGE: _apply_stage_change,
}


# --- helpers ---------------------------------------------------------------------------------


def _optional[E: StrEnum](enum_cls: type[E], value: str | None) -> E | None:
    return None if value is None else enum_cls(value)


def _exactly_one[T](session: Session, query: Select[tuple[T]], what: str) -> T:
    rows = session.scalars(query).all()
    if len(rows) != 1:
        raise TimelineError(f"Expected exactly one {what}, found {len(rows)}.")
    return rows[0]
