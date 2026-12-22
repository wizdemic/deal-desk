"""Saving a resolved quick-log entry: the event, a new buyer if confirmed, a campaign touch.

The entry happens at the current sim time and is logged by the acting broker. The event keeps
the text as typed and the parser version, so any entry can be traced back to its rules.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.clock import sim_now
from dealdesk.models import Broker, Buyer, BuyerIdentity, Event, Touch
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.campaign import TouchKind
from dealdesk.quicklog.parser import PARSER_VERSION
from dealdesk.quicklog.resolve import Resolved


class CantSave(ValueError):
    """The entry isn't complete, or it would create a buyer nobody confirmed."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(" ".join(problems))
        self.problems = problems


@dataclass
class Saved:
    event: Event
    new_buyer: Buyer | None  # set when this entry created the buyer


def save_entry(
    session: Session, resolved: Resolved, text: str, broker: Broker, *, create_buyer: bool
) -> Saved:
    """Write the entry. Raises CantSave instead of writing anything partial. Doesn't commit."""
    if not resolved.ok:
        raise CantSave(resolved.parsed.problems + resolved.problems)
    if resolved.creates_buyer and not create_buyer:
        raise CantSave([f"@{resolved.buyer.typed} is a new buyer: confirm to create them."])

    now = sim_now(session)
    parsed = resolved.parsed
    new_buyer = None
    if resolved.creates_buyer:
        new_buyer = _create_buyer(session, resolved.buyer.typed, broker, now)
    buyer_id = new_buyer.id if new_buyer else (resolved.buyer.id if resolved.buyer else None)

    details: dict[str, object] = {"quicklog": {"text": text, "parser_version": PARSER_VERSION}}
    if parsed.topic is not None:
        details["topic"] = parsed.topic
    if parsed.amount is not None:
        details["amount"] = parsed.amount
    event = Event(
        occurred_at=now,
        ingested_at=now,
        broker_id=broker.id,
        deal_id=resolved.deal.id if resolved.deal else None,
        buyer_id=buyer_id,
        type=parsed.type,
        channel=parsed.channel,
        direction=parsed.direction,
        payload_json=details,
        note=parsed.note,
        pass_reason=parsed.pass_reason,
        campaign_id=resolved.campaign.id if resolved.campaign else None,
    )
    session.add(event)
    if resolved.campaign and buyer_id is not None:
        self_reported_touch(session, resolved.campaign.id, buyer_id, now)
    session.flush()
    return Saved(event=event, new_buyer=new_buyer)


def _create_buyer(session: Session, handle: str, broker: Broker, now: datetime) -> Buyer:
    """A buyer known only by the handle typed: "@daniel" becomes "Daniel" (renamable later)."""
    buyer = Buyer(display_name=handle.title(), created_by_broker_id=broker.id, created_at=now)
    session.add(buyer)
    session.flush()  # gives the buyer its id
    for kind in (IdentityKind.NAME, IdentityKind.PLATFORM):
        session.add(BuyerIdentity(buyer_id=buyer.id, kind=kind, value_normalised=handle))
    return buyer


def self_reported_touch(session: Session, campaign_id: int, buyer_id: int, now: datetime) -> None:
    """A campaign on an entry means "this buyer says it reached them"; record it once per buyer.

    Used by both the shorthand (`camp:`) and the log form.
    """
    exists = session.scalar(
        select(Touch.id).where(
            Touch.campaign_id == campaign_id,
            Touch.buyer_id == buyer_id,
            Touch.kind == TouchKind.SELF_REPORTED,
        )
    )
    if exists is None:
        session.add(
            Touch(campaign_id=campaign_id, buyer_id=buyer_id, kind=TouchKind.SELF_REPORTED, at=now)
        )
