"""Next-step rules, version 1 (SPEC F2): which deals and buyers need the broker's attention.

Pure functions over a plain snapshot of the world at one sim time, like tracker/funnel.py, so
every rule can be tested without a database. Each rule returns Triggers: the facts that made
it fire (evidence ids) and the numbers a template needs (params). Wording, drafts and step
states belong to step 6c. Bump RULES_VERSION whenever a definition here changes; it's stored
with every next step and digest.

Slice 1 runs R1, R3, R5, R7 and R8. R2, R4 and R6 depend on buyer tiers and buy-box fit,
so they stay off until buyer qualification (F3) exists (SPEC F2, "F2 before F3 exists").
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from dealdesk.models.core import DealStage
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.models.next_steps import RuleId
from dealdesk.tracker.funnel import CONTACT_TYPES, QUIET_BEFORE_CONTACT

RULES_VERSION = "rules.v1"

# Deals still being worked. Closed and withdrawn deals get no suggestions at all.
ACTIVE = frozenset({DealStage.ONBOARDING, DealStage.LIVE, DealStage.LOI, DealStage.DD})

REPLY_WITHIN = timedelta(hours=48)  # R1
SELLER_OVERDUE = timedelta(days=5)  # R3
PASS_WINDOW = timedelta(days=21)  # R5
SAME_REASON_PASSES = 3  # R5
QUIET_FOR = timedelta(days=14)  # R7
TOUCH_WINDOW = timedelta(days=7)  # R8: "this week", as the seven days up to now
TOUCHES_BEFORE_WARNING = 2  # R8

# Talking to the buyer answers whatever they asked, whoever called whom.
CONVERSATIONS = frozenset({EventType.CALL, EventType.MEETING})


# --- the snapshot the rules read ------------------------------------------------------------------


@dataclass(frozen=True)
class DealState:
    id: int
    stage: DealStage
    # When the deal last became live: its last stage change to live, else when its first
    # listing copy went up. None if it has never been listed.
    live_since: datetime | None


@dataclass(frozen=True)
class RuleEvent:
    """One event, as far as the rules care. Only events that have reached Dealdesk are given."""

    id: int
    at: datetime  # occurred_at
    deal_id: int
    buyer_id: int | None
    broker_id: int
    type: EventType
    direction: Direction | None
    pass_reason: PassReason | None = None
    note: str | None = None
    topic: str | None = None  # from the event's details, for diligence questions


@dataclass(frozen=True)
class Wanter:
    """A buyer waiting on something from the seller."""

    id: int
    name: str


@dataclass(frozen=True)
class RequestedItem:
    """A checklist item in the `requested` state."""

    id: int
    deal_id: int
    label: str
    requested_at: datetime
    wanted_by: tuple[Wanter, ...] = ()  # buyers waiting on it, by id


@dataclass(frozen=True)
class OpenBlocker:
    id: int
    deal_id: int
    description: str
    opened_at: datetime
    wanted_by: tuple[Wanter, ...] = ()


@dataclass(frozen=True)
class SentTouch:
    """A campaign send to a buyer (Touch kind `sent`), e.g. an email blast."""

    id: int
    at: datetime
    deal_id: int
    buyer_id: int


@dataclass(frozen=True)
class Snapshot:
    now: datetime
    deals: Sequence[DealState]
    events: Sequence[RuleEvent]
    requested_items: Sequence[RequestedItem] = ()
    open_blockers: Sequence[OpenBlocker] = ()
    sent_touches: Sequence[SentTouch] = ()


# --- what a rule returns ----------------------------------------------------------------------


@dataclass(frozen=True)
class Evidence:
    kind: Literal["event", "checklist_item", "seller_blocker", "touch"]
    id: int


@dataclass(frozen=True)
class Trigger:
    rule_id: RuleId
    deal_id: int
    buyer_id: int | None
    evidence: tuple[Evidence, ...]
    params: dict = field(default_factory=dict)  # JSON-ready values for the templates


def evaluate(snapshot: Snapshot) -> list[Trigger]:
    """Every trigger that fires at `snapshot.now`, rule by rule, in a stable order."""
    return [
        *r1_buyer_waiting(snapshot),
        *r3_seller_overdue(snapshot),
        *r5_repeated_pass_reason(snapshot),
        *r7_gone_quiet(snapshot),
        *r8_touched_too_often(snapshot),
    ]


# --- R1: a buyer is waiting on the broker -----------------------------------------------------


def r1_buyer_waiting(s: Snapshot) -> list[Trigger]:
    """A buyer's message, question or call request, or a promise the broker made, has gone
    more than 48 sim-hours without the broker getting back to them.

    Getting back means any broker outbound to that buyer on that deal strictly after it, or a
    call or meeting either way. A promise logged together with the reply that made it is
    still open: only something later can deliver it. A pass ends the wait: the buyer has left.
    """
    active = _active(s, ACTIVE)
    triggers = []
    for (deal_id, buyer_id), events in _by_pair(s.events, active).items():
        waiting: list[RuleEvent] = []
        for e in events:  # oldest first
            if e.type is EventType.PASS:
                waiting = []
            elif e.type in CONVERSATIONS:
                waiting = []
            elif e.direction is Direction.OUTBOUND:
                # Answers everything logged before it; a promise starts its own wait.
                waiting = [w for w in waiting if w.at >= e.at]
                if e.type is EventType.OPEN_ASK_ON_BROKER:
                    waiting.append(e)
            elif e.direction is Direction.INBOUND and e.type in CONTACT_TYPES:
                waiting.append(e)
        if not waiting:
            continue
        first = waiting[0]
        if s.now - first.at <= REPLY_WITHIN:
            continue
        promise = first.type is EventType.OPEN_ASK_ON_BROKER
        triggers.append(
            Trigger(
                RuleId.R1,
                deal_id,
                buyer_id,
                tuple(Evidence("event", w.id) for w in waiting),
                {
                    "waiting_for": "promise" if promise else "reply",
                    "asked": first.type.value,  # message, diligence_question, call_requested...
                    "since": first.at.isoformat(),
                    "hours": int((s.now - first.at) / timedelta(hours=1)),
                    "note": first.note,  # the original question, or what was promised
                    "topic": first.topic,
                },
            )
        )
    return triggers


# --- R3: the seller owes something ------------------------------------------------------------


def r3_seller_overdue(s: Snapshot) -> list[Trigger]:
    """Checklist items requested more than 5 days ago and not yet received, and blockers open
    more than 5 days. One trigger per deal, listing everything outstanding, oldest first,
    each with the names of the buyers waiting on it."""
    active = _active(s, ACTIVE)
    items: dict[int, list[RequestedItem]] = defaultdict(list)
    blockers: dict[int, list[OpenBlocker]] = defaultdict(list)
    for i in s.requested_items:
        if i.deal_id in active and s.now - i.requested_at > SELLER_OVERDUE:
            items[i.deal_id].append(i)
    for b in s.open_blockers:
        if b.deal_id in active and s.now - b.opened_at > SELLER_OVERDUE:
            blockers[b.deal_id].append(b)
    triggers = []
    for deal_id in sorted(items.keys() | blockers.keys()):
        overdue_items = sorted(items[deal_id], key=lambda i: (i.requested_at, i.id))
        overdue_blockers = sorted(blockers[deal_id], key=lambda b: (b.opened_at, b.id))
        triggers.append(
            Trigger(
                RuleId.R3,
                deal_id,
                None,
                (
                    *(Evidence("checklist_item", i.id) for i in overdue_items),
                    *(Evidence("seller_blocker", b.id) for b in overdue_blockers),
                ),
                {
                    "items": [
                        {
                            "label": i.label,
                            "days": _days(s.now - i.requested_at),
                            "buyers": [w.name for w in i.wanted_by],
                        }
                        for i in overdue_items
                    ],
                    "blockers": [
                        {
                            "description": b.description,
                            "days": _days(s.now - b.opened_at),
                            "buyers": [w.name for w in b.wanted_by],
                        }
                        for b in overdue_blockers
                    ],
                },
            )
        )
    return triggers


# --- R5: buyers keep passing for the same reason ------------------------------------------------


def r5_repeated_pass_reason(s: Snapshot) -> list[Trigger]:
    """Three or more passes with the same reason on a deal in the last 21 days: time for a
    conversation with the seller about it. `other` is no theme, so it never counts."""
    active = _active(s, ACTIVE)
    passes: dict[int, dict[PassReason, list[RuleEvent]]] = defaultdict(lambda: defaultdict(list))
    for e in s.events:
        if (
            e.type is EventType.PASS
            and e.deal_id in active
            and e.pass_reason not in (None, PassReason.OTHER)
            and s.now - PASS_WINDOW <= e.at < s.now
        ):
            passes[e.deal_id][e.pass_reason].append(e)
    triggers = []
    for deal_id in sorted(passes):
        themes = {
            reason: events
            for reason, events in passes[deal_id].items()
            if len(events) >= SAME_REASON_PASSES
        }
        if not themes:
            continue
        ordered = sorted(themes.items(), key=lambda item: (-len(item[1]), item[0]))
        triggers.append(
            Trigger(
                RuleId.R5,
                deal_id,
                None,
                tuple(Evidence("event", e.id) for _, events in ordered for e in events),
                {"reasons": [{"reason": r.value, "count": len(events)} for r, events in ordered]},
            )
        )
    return triggers


# --- R7: the deal has gone quiet ---------------------------------------------------------------


def r7_gone_quiet(s: Snapshot) -> list[Trigger]:
    """A live deal, live for at least 14 days, with no new NDA and no buyer-initiated contact
    in the last 14 days: time to review the listing copy (F1).

    Buyer-initiated contact uses the funnel's definition (tracker/funnel.py): an inbound
    message with no broker outbound to that buyer on that deal in the 7 days before it.
    """
    live = _active(s, {DealStage.LIVE})
    signals: dict[int, list[RuleEvent]] = defaultdict(list)
    for (deal_id, _buyer), events in _by_pair(s.events, live).items():
        last_outbound: datetime | None = None
        for e in events:
            if e.type is EventType.NDA_SIGNED:
                signals[deal_id].append(e)
            elif e.direction is Direction.INBOUND and e.type in CONTACT_TYPES:
                if last_outbound is None or e.at - last_outbound > QUIET_BEFORE_CONTACT:
                    signals[deal_id].append(e)
            if e.direction is Direction.OUTBOUND:
                last_outbound = e.at
    triggers = []
    for deal in s.deals:
        if deal.id not in live or deal.live_since is None or s.now - deal.live_since < QUIET_FOR:
            continue
        latest = max(signals[deal.id], key=lambda e: e.at, default=None)
        if latest is not None and s.now - latest.at < QUIET_FOR:
            continue
        quiet_since = max(deal.live_since, latest.at) if latest else deal.live_since
        triggers.append(
            Trigger(
                RuleId.R7,
                deal.id,
                None,
                (Evidence("event", latest.id),) if latest else (),
                {
                    "quiet_days": _days(s.now - quiet_since),
                    "last_signal": latest.at.isoformat() if latest else None,
                },
            )
        )
    return triggers


# --- R8: the firm is crowding a buyer -----------------------------------------------------------


def r8_touched_too_often(s: Snapshot) -> list[Trigger]:
    """A buyer the firm reached out to two or more times in the last 7 days, across all
    brokers and deals. A warning only: the step never suggests contacting them again.

    Reaching out means a campaign send, or a broker message the buyer didn't prompt: outbound
    with no inbound from that buyer on that deal in the 7 days before. Replies to a buyer who
    is asking questions are a conversation, not crowding, so they don't count.
    One trigger per (deal, buyer) the firm reached out on, each listing every touch.
    """
    touches: dict[int, list[tuple[datetime, int, Evidence]]] = defaultdict(list)
    for (deal_id, buyer_id), events in _by_pair(s.events, None).items():
        last_inbound: datetime | None = None
        for e in events:
            if e.direction is Direction.INBOUND:
                last_inbound = e.at
            elif e.direction is Direction.OUTBOUND and e.type is EventType.MESSAGE:
                prompted = last_inbound is not None and e.at - last_inbound <= QUIET_BEFORE_CONTACT
                if not prompted and s.now - TOUCH_WINDOW <= e.at < s.now:
                    touches[buyer_id].append((e.at, deal_id, Evidence("event", e.id)))
    for t in s.sent_touches:
        if s.now - TOUCH_WINDOW <= t.at < s.now:
            touches[t.buyer_id].append((t.at, t.deal_id, Evidence("touch", t.id)))

    active = _active(s, ACTIVE)
    triggers = []
    for buyer_id in sorted(touches):
        found = sorted(touches[buyer_id], key=lambda t: (t[0], t[2].id))
        if len(found) < TOUCHES_BEFORE_WARNING:
            continue
        deals = sorted({deal_id for _, deal_id, _ in found})
        for deal_id in deals:
            if deal_id not in active:
                continue
            triggers.append(
                Trigger(
                    RuleId.R8,
                    deal_id,
                    buyer_id,
                    tuple(evidence for _, _, evidence in found),
                    {"touches": len(found), "deal_ids": deals},
                )
            )
    return triggers


# --- helpers ----------------------------------------------------------------------------------


def _active(s: Snapshot, stages: Iterable[DealStage]) -> set[int]:
    wanted = set(stages)
    return {d.id for d in s.deals if d.stage in wanted}


def _by_pair(
    events: Sequence[RuleEvent], deal_ids: set[int] | None
) -> dict[tuple[int, int], list[RuleEvent]]:
    """Events with a buyer, grouped by (deal, buyer), each group oldest first (ties by id)."""
    pairs: dict[tuple[int, int], list[RuleEvent]] = defaultdict(list)
    for e in sorted(events, key=lambda e: (e.at, e.id)):
        if e.buyer_id is not None and (deal_ids is None or e.deal_id in deal_ids):
            pairs[(e.deal_id, e.buyer_id)].append(e)
    return dict(sorted(pairs.items()))


def _days(span: timedelta) -> int:
    return span.days
