"""Logging from the form (SPEC F0.3): the fields a broker picked in the log dialog, checked and
saved as one event.

The rules are the shorthand's, applied to fields instead of typed text: a buyer or a deal (or
both); a pass, offer or NDA needs both; a note has no direction or channel; an unset direction
or channel takes the same default. On top of those, the form's extra fields must fit the type
(an amount only on an offer, a topic only on a question), so a stale value left in a hidden
field can't be saved by mistake.

The server checks everything, even what the form already prevents: it's the source of truth
(SPEC §8), and the API can be called without the form.
"""

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.clock import sim_now
from dealdesk.models import Broker, Buyer, BuyerIdentity, Campaign, Deal, Event
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.events import Channel, Direction, EventType, PassReason
from dealdesk.quicklog.parser import DIRECTIONLESS, default_channel, default_direction
from dealdesk.quicklog.save import CantSave, Saved, self_reported_touch

FORM_VERSION = 1  # stored with every saved entry; bump when these rules change

# What can be logged by hand. Call requests, broker promises and corrections arrive other ways.
LOGGABLE = {
    EventType.NOTE,
    EventType.CALL,
    EventType.MESSAGE,
    EventType.MEETING,
    EventType.DILIGENCE_QUESTION,
    EventType.NDA_SIGNED,
    EventType.OFFER,
    EventType.PASS,
}
NEEDS_BOTH = {EventType.PASS: "A pass", EventType.OFFER: "An offer", EventType.NDA_SIGNED: "An NDA"}


@dataclass
class FormEntry:
    type: EventType
    buyer_id: int | None = None
    new_buyer: str | None = None  # the name of a buyer to create instead
    deal_slug: str | None = None
    direction: Direction | None = None  # None: the type's default
    channel: Channel | None = None  # None: the type's default
    topic: str | None = None  # questions only
    amount: int | None = None  # offers only, whole dollars
    pass_reason: PassReason | None = None  # passes only
    campaign_id: int | None = None  # "this buyer came from that campaign"
    note: str | None = None


@dataclass
class _Found:
    """What the entry's ids and names point at, once checked."""

    buyer: Buyer | None = None
    deal: Deal | None = None
    campaign: Campaign | None = None


def save_form(session: Session, entry: FormEntry, broker: Broker) -> Saved:
    """Write the entry at the current sim time. Raises CantSave, writing nothing, if any check
    fails; every problem is listed at once, so the form can show them together. Doesn't commit.
    """
    new_name = (entry.new_buyer or "").strip() or None
    note = (entry.note or "").strip() or None
    topic = (entry.topic or "").strip() or None
    found, problems = _check(session, entry, new_name, note, topic)
    if problems:
        raise CantSave(problems)

    now = sim_now(session)
    new_buyer = _create_buyer(session, new_name, broker, now) if new_name else None
    buyer = new_buyer or found.buyer
    if entry.type in DIRECTIONLESS:
        direction, channel = None, None
    else:
        direction = entry.direction or default_direction(entry.type)
        channel = entry.channel or default_channel(entry.type)

    details: dict[str, object] = {"form": {"version": FORM_VERSION}}
    if topic is not None:
        details["topic"] = topic
    if entry.amount is not None:
        details["amount"] = entry.amount
    event = Event(
        occurred_at=now,
        ingested_at=now,
        broker_id=broker.id,
        deal_id=found.deal.id if found.deal else None,
        buyer_id=buyer.id if buyer else None,
        type=entry.type,
        channel=channel,
        direction=direction,
        payload_json=details,
        note=note,
        pass_reason=entry.pass_reason,
        campaign_id=found.campaign.id if found.campaign else None,
    )
    session.add(event)
    if found.campaign and buyer is not None:
        self_reported_touch(session, found.campaign.id, buyer.id, now)
    session.flush()
    return Saved(event=event, new_buyer=new_buyer)


def _check(
    session: Session,
    entry: FormEntry,
    new_name: str | None,
    note: str | None,
    topic: str | None,
) -> tuple[_Found, list[str]]:
    found, problems = _Found(), []
    kind = entry.type
    if kind not in LOGGABLE:
        problems.append(f"A {kind.value.replace('_', ' ')} can't be logged by hand.")

    # Who and what it's about.
    if entry.buyer_id is not None and new_name is not None:
        problems.append("Pick a buyer or create one, not both.")
    if entry.buyer_id is not None:
        found.buyer = session.get(Buyer, entry.buyer_id)
        if found.buyer is None or found.buyer.merged_into_id is not None:
            problems.append("That buyer doesn't exist.")
    if new_name is not None and _name_taken(session, new_name):
        problems.append(f"There's already a buyer called {new_name}: pick them from the list.")
    if entry.deal_slug is not None:
        found.deal = session.scalar(select(Deal).where(Deal.slug == entry.deal_slug))
        if found.deal is None:
            problems.append("That deal doesn't exist.")
    has_buyer = entry.buyer_id is not None or new_name is not None
    has_deal = entry.deal_slug is not None
    if not has_buyer and not has_deal:
        problems.append("Pick a buyer or a deal, or both.")
    elif kind in NEEDS_BOTH and not (has_buyer and has_deal):
        problems.append(f"{NEEDS_BOTH[kind]} needs both a buyer and a deal.")

    # The fields that belong to one type each.
    if kind is EventType.NOTE and note is None:
        problems.append("Write the note.")
    if kind in DIRECTIONLESS and (entry.direction is not None or entry.channel is not None):
        problems.append("A note has no direction or channel.")
    _only_for(problems, kind, EventType.DILIGENCE_QUESTION, topic, "a topic")
    _only_for(problems, kind, EventType.OFFER, entry.amount, "an amount")
    _only_for(problems, kind, EventType.PASS, entry.pass_reason, "a reason")

    # The campaign that brought the buyer in, which must be one of the deal's.
    if entry.campaign_id is not None:
        found.campaign = session.get(Campaign, entry.campaign_id)
        if found.campaign is None:
            problems.append("That campaign doesn't exist.")
        elif found.deal is None or found.campaign.deal_id != found.deal.id:
            problems.append("That campaign isn't on this deal.")
    return found, problems


OWNERS = {
    EventType.DILIGENCE_QUESTION: "a question",
    EventType.OFFER: "an offer",
    EventType.PASS: "a pass",
}


def _only_for(
    problems: list[str], kind: EventType, owner: EventType, value: object, field: str
) -> None:
    """A field that one type needs and every other type must leave empty."""
    name = OWNERS[owner]
    if kind is owner and value is None:
        problems.append(f"{name.capitalize()} needs {field}.")
    elif kind is not owner and value is not None:
        problems.append(f"Only {name} has {field}.")


def _name_taken(session: Session, name: str) -> bool:
    """Whether a current buyer already goes by this name (case aside): creating them again
    would split one person's history across two buyers."""
    return (
        session.scalar(
            select(Buyer.id)
            .join(BuyerIdentity, BuyerIdentity.buyer_id == Buyer.id)
            .where(
                Buyer.merged_into_id.is_(None),
                BuyerIdentity.kind == IdentityKind.NAME,
                BuyerIdentity.value_normalised == name.lower(),
            )
            .limit(1)
        )
        is not None
    )


def _create_buyer(session: Session, name: str, broker: Broker, now: datetime) -> Buyer:
    """A buyer known by the name typed, recognised the way seeded buyers are: by that name, and
    by a platform handle made from it ("Daniel Okafor" → "danielokafor"), so the shorthand
    resolver finds them too."""
    buyer = Buyer(display_name=name, created_by_broker_id=broker.id, created_at=now)
    session.add(buyer)
    session.flush()  # gives the buyer its id
    lowered = name.lower()
    handle = re.sub(r"[^a-z0-9]", "", lowered)
    session.add(BuyerIdentity(buyer_id=buyer.id, kind=IdentityKind.NAME, value_normalised=lowered))
    if handle:
        session.add(
            BuyerIdentity(buyer_id=buyer.id, kind=IdentityKind.PLATFORM, value_normalised=handle)
        )
    return buyer
