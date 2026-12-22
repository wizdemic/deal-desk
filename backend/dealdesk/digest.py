"""The weekly round-up (SPEC F2): one frozen digest per broker per week.

`generate` runs on every Advance, right after the steps sync, for the week that has just
ended. It stores everything the digest page shows as JSON, so later data never rewrites an old
digest: an event that arrives late shows up in the next week's numbers, and the digest page
says how many arrived late for its week (api/digests.py) rather than changing.

What's in it, top to bottom (SPEC F2 layout):
1. Buyers waiting on you: R1 on the broker's deals, longest wait first, with draft replies,
   and anything each buyer is also waiting on from the seller.
2. Seller-side blockers: R3 on the broker's deals, oldest first, with chase messages and the
   buyers waiting on each item.
3. One card per active deal, most urgent first: this week's numbers against last week's,
   checklist progress, the most engaged buyers, this week's pass reasons, and up to three
   open next steps.
4. Lower priority: stalled deals (R7) and recurring objections (R5). Re-routing waits for R6.

Week numbers count events in the week they *arrived* (ingested_at), so a late event is
counted once, in the week the broker first saw it, and frozen digests stay consistent.
Buyer tiers don't exist until F3, so the cards show most engaged buyers instead (SPEC "F2
before F3 exists"). The urgency score is versioned like the rules and stored with the digest.
"""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dealdesk.clock import week_start
from dealdesk.models import Broker, Buyer, ChecklistItem, Deal, Digest, Event, NextStep
from dealdesk.models.core import DealStage
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.models.next_steps import RuleId, StepStatus
from dealdesk.models.seller import ChecklistStatus
from dealdesk.rules.load import load_snapshot
from dealdesk.rules.v1 import ACTIVE, RULES_VERSION, Snapshot, Trigger, evaluate
from dealdesk.steps import Names
from dealdesk.templates import render
from dealdesk.tracker.funnel import CALL_TYPES, CONTACT_TYPES, QUIET_BEFORE_CONTACT

# v2: seller items name the buyers waiting on them; waiting buyers list what else they await.
DIGEST_VERSION = "digest.v2"  # bump when the payload's shape or contents change
URGENCY_VERSION = "urgency.v1"  # bump when the score below changes

# urgency.v1 = 3 per waiting buyer + 1 per week the oldest seller item is overdue + 5 if stalled.
# The oldest item, not the sum, so a deal with a long checklist doesn't drown out the rest.
PER_WAITING_BUYER = 3
PER_OVERDUE_DAY = 1 / 7
IF_STALLED = 5

STEPS_PER_DEAL = 3
ENGAGED_PER_DEAL = 3


# --- the payload (stored as JSON, and what the API returns) ----------------------------------


class DealRef(BaseModel):
    slug: str
    name: str


class BuyerRef(BaseModel):
    id: int
    name: str


class Waiting(BaseModel):
    deal: DealRef
    buyer: BuyerRef
    waiting_for: str  # reply | promise
    asked: str  # the event type that started the wait
    since: datetime
    hours: int
    note: str | None
    topic: str | None
    wording: str
    draft: str
    step_id: int | None  # the open next step for it, if there is one
    # Checklist items and blockers this buyer is waiting on from the seller, on this deal.
    # Defaults keep digests stored before v2 readable.
    also_waiting_on: list[str] = []


class ItemAge(BaseModel):
    label: str
    days: int
    buyers: list[str] = []  # who is waiting on it


class BlockerAge(BaseModel):
    description: str
    days: int
    buyers: list[str] = []


class SellerChase(BaseModel):
    deal: DealRef
    items: list[ItemAge]
    blockers: list[BlockerAge]
    wording: str
    draft: str
    step_id: int | None


class WeekCounts(BaseModel):
    ndas: int = 0
    contacts: int = 0  # buyer-initiated, as the tracker counts them
    calls: int = 0
    offers: int = 0
    passes: int = 0


class ChecklistProgress(BaseModel):
    total: int
    received: int  # received or verified
    verified: int


class EngagedBuyer(BaseModel):
    buyer: BuyerRef
    contacts: int  # contacts they started
    questions: int  # diligence questions asked
    calls: int  # calls or meetings held


class PassTheme(BaseModel):
    reason: PassReason
    count: int


class StepRef(BaseModel):
    id: int
    rule_id: RuleId
    wording: str
    status: StepStatus


class Urgency(BaseModel):
    score: float
    waiting: int
    oldest_seller_days: int
    stalled: bool


class DealCard(BaseModel):
    deal: DealRef
    stage: DealStage
    urgency: Urgency
    this_week: WeekCounts
    last_week: WeekCounts
    checklist: ChecklistProgress
    engaged: list[EngagedBuyer]
    pass_themes: list[PassTheme]  # passes that arrived this week, most common first
    steps: list[StepRef]


class Stalled(BaseModel):
    deal: DealRef
    quiet_days: int
    wording: str


class Objection(BaseModel):
    deal: DealRef
    reasons: list[PassTheme]
    wording: str
    draft: str


class DigestPayload(BaseModel):
    digest_version: str
    urgency_version: str
    week: int
    now: datetime
    waiting: list[Waiting]
    seller: list[SellerChase]
    deals: list[DealCard]
    stalled: list[Stalled]
    objections: list[Objection]


# --- pure helpers, tested on their own ------------------------------------------------------


@dataclass(frozen=True)
class Logged:
    """One buyer event on a deal, with both its times."""

    buyer_id: int
    type: EventType
    direction: Direction | None
    occurred_at: datetime
    ingested_at: datetime
    pass_reason: PassReason | None = None


def started_contacts(events: Sequence[Logged]) -> list[Logged]:
    """Inbound contacts with no broker outbound to that buyer in the 7 days before: the
    tracker's buyer-initiated contact (tracker/funnel.py), for one deal's events."""
    started = []
    last_outbound: dict[int, datetime] = {}
    for e in sorted(events, key=lambda e: e.occurred_at):
        if e.direction is Direction.INBOUND and e.type in CONTACT_TYPES:
            before = last_outbound.get(e.buyer_id)
            if before is None or e.occurred_at - before > QUIET_BEFORE_CONTACT:
                started.append(e)
        if e.direction is Direction.OUTBOUND:
            last_outbound[e.buyer_id] = e.occurred_at
    return started


def week_counts(events: Sequence[Logged], start: datetime, end: datetime) -> WeekCounts:
    """One deal's numbers for the events that arrived in [start, end)."""

    def arrived(e: Logged) -> bool:
        return start <= e.ingested_at < end

    counts = WeekCounts(contacts=sum(arrived(e) for e in started_contacts(events)))
    for e in events:
        if not arrived(e):
            continue
        if e.type is EventType.NDA_SIGNED:
            counts.ndas += 1
        elif e.type in CALL_TYPES:
            counts.calls += 1
        elif e.type is EventType.OFFER:
            counts.offers += 1
        elif e.type is EventType.PASS:
            counts.passes += 1
    return counts


def most_engaged(events: Sequence[Logged]) -> list[tuple[int, int, int, int]]:
    """(buyer id, contacts started, questions, calls) for one deal's top buyers by their sum,
    ties to whoever was active most recently. Buyers who passed have left, so they're out."""
    passed = {e.buyer_id for e in events if e.type is EventType.PASS}
    contacts = Counter(e.buyer_id for e in started_contacts(events))
    questions = Counter(
        e.buyer_id
        for e in events
        if e.type is EventType.DILIGENCE_QUESTION and e.direction is Direction.INBOUND
    )
    calls = Counter(e.buyer_id for e in events if e.type in CALL_TYPES)
    latest: dict[int, datetime] = {}
    for e in events:
        latest[e.buyer_id] = max(latest.get(e.buyer_id, e.occurred_at), e.occurred_at)
    scored = [
        (b, contacts[b], questions[b], calls[b])
        for b in contacts.keys() | questions.keys() | calls.keys()
        if b not in passed
    ]
    scored.sort(key=lambda s: (-(s[1] + s[2] + s[3]), -latest[s[0]].timestamp(), s[0]))
    return scored[:ENGAGED_PER_DEAL]


def pass_themes(events: Sequence[Logged], start: datetime, end: datetime) -> list[PassTheme]:
    reasons = Counter(
        e.pass_reason
        for e in events
        if e.type is EventType.PASS and e.pass_reason and start <= e.ingested_at < end
    )
    ordered = sorted(reasons.items(), key=lambda item: (-item[1], item[0].value))
    return [PassTheme(reason=r, count=n) for r, n in ordered]


def urgency(waiting: int, oldest_seller_days: int, stalled: bool) -> Urgency:
    score = (
        PER_WAITING_BUYER * waiting
        + PER_OVERDUE_DAY * oldest_seller_days
        + (IF_STALLED if stalled else 0)
    )
    return Urgency(
        score=round(score, 1),
        waiting=waiting,
        oldest_seller_days=oldest_seller_days,
        stalled=stalled,
    )


# --- generating ----------------------------------------------------------------------------


def generate(session: Session, week: int, now: datetime) -> int:
    """Store every broker's digest for `week`, as of `now` (the moment after it ended).
    A broker who already has one for the week keeps it. Returns how many were made."""
    snapshot = load_snapshot(session, now)
    inputs = _Inputs(session, snapshot, evaluate(snapshot), now)
    made = 0
    for broker in session.scalars(select(Broker).order_by(Broker.id)):
        exists = session.scalar(
            select(Digest.id).where(Digest.broker_id == broker.id, Digest.sim_week == week)
        )
        if exists is not None:
            continue
        payload = inputs.payload(broker.id, week)
        session.add(
            Digest(
                broker_id=broker.id,
                sim_week=week,
                payload_json=payload.model_dump(mode="json"),
                rules_version=RULES_VERSION,
                created_at=now,
            )
        )
        made += 1
    session.flush()
    return made


class _Inputs:
    """Everything the digests need, loaded once and shared by every broker's digest."""

    def __init__(
        self, session: Session, snapshot: Snapshot, triggers: list[Trigger], now: datetime
    ) -> None:
        self.now = now
        self.triggers = triggers

        # (deal, buyer) -> what that buyer is waiting on from the seller, at any age.
        self.from_seller: dict[tuple[int, int], list[str]] = defaultdict(list)
        for item in snapshot.requested_items:
            for w in item.wanted_by:
                self.from_seller[(item.deal_id, w.id)].append(item.label)
        for blocker in snapshot.open_blockers:
            for w in blocker.wanted_by:
                self.from_seller[(blocker.deal_id, w.id)].append(blocker.description)
        self.names = Names(session, triggers)
        self.deals = session.scalars(select(Deal).order_by(Deal.name, Deal.id)).all()

        self.events: dict[int, list[Logged]] = defaultdict(list)
        for deal_id, *row in session.execute(
            select(
                Event.deal_id,
                Event.buyer_id,
                Event.type,
                Event.direction,
                Event.occurred_at,
                Event.ingested_at,
                Event.pass_reason,
            ).where(
                Event.deal_id.is_not(None), Event.buyer_id.is_not(None), Event.ingested_at <= now
            )
        ).all():
            self.events[deal_id].append(Logged(*row))

        self.buyer_names = dict(
            session.execute(
                select(Buyer.id, Buyer.display_name).where(
                    Buyer.id.in_({e.buyer_id for es in self.events.values() for e in es})
                )
            ).all()
        )

        self.checklists: dict[int, Counter[ChecklistStatus]] = defaultdict(Counter)
        for deal_id, status, n in session.execute(
            select(ChecklistItem.deal_id, ChecklistItem.status, func.count()).group_by(
                ChecklistItem.deal_id, ChecklistItem.status
            )
        ).all():
            self.checklists[deal_id][status] = n

        open_steps = session.scalars(
            select(NextStep)
            .where(NextStep.status.in_([StepStatus.PROPOSED, StepStatus.ACCEPTED]))
            .order_by(NextStep.created_at, NextStep.id)
        ).all()
        self.step_ids = {(s.rule_id, s.deal_id, s.buyer_id): s.id for s in open_steps}
        self.steps: dict[int, list[NextStep]] = defaultdict(list)
        for s in open_steps:
            self.steps[s.deal_id].append(s)

    def payload(self, broker_id: int, week: int) -> DigestPayload:
        mine = [d for d in self.deals if d.owner_broker_id == broker_id]
        refs = {d.id: DealRef(slug=d.slug, name=d.name) for d in mine}
        fired: dict[RuleId, list[Trigger]] = defaultdict(list)
        for t in self.triggers:
            if t.deal_id in refs:
                fired[t.rule_id].append(t)

        waiting = sorted(
            (self._waiting(t, refs[t.deal_id]) for t in fired[RuleId.R1]),
            key=lambda w: (-w.hours, w.deal.name, w.buyer.name),
        )
        seller = sorted(
            (self._seller(t, refs[t.deal_id]) for t in fired[RuleId.R3]),
            key=lambda s: (-_oldest(s), s.deal.name),
        )
        stalled = [
            Stalled(
                deal=refs[t.deal_id],
                quiet_days=t.params["quiet_days"],
                wording=self._render(t)[0],
            )
            for t in fired[RuleId.R7]
        ]
        objections = [self._objection(t, refs[t.deal_id]) for t in fired[RuleId.R5]]

        start, end = week_start(week), week_start(week + 1)
        cards = []
        for deal in mine:
            if deal.stage not in ACTIVE:
                continue
            events = self.events[deal.id]
            chase = next((s for s in seller if s.deal.slug == deal.slug), None)
            score = urgency(
                waiting=sum(w.deal.slug == deal.slug for w in waiting),
                oldest_seller_days=_oldest(chase) if chase else 0,
                stalled=any(s.deal.slug == deal.slug for s in stalled),
            )
            checklist = self.checklists[deal.id]
            cards.append(
                DealCard(
                    deal=refs[deal.id],
                    stage=deal.stage,
                    urgency=score,
                    this_week=week_counts(events, start, end),
                    last_week=week_counts(events, week_start(week - 1), start),
                    checklist=ChecklistProgress(
                        total=checklist.total(),
                        received=checklist[ChecklistStatus.RECEIVED]
                        + checklist[ChecklistStatus.VERIFIED],
                        verified=checklist[ChecklistStatus.VERIFIED],
                    ),
                    engaged=[
                        EngagedBuyer(
                            buyer=BuyerRef(id=b, name=self.buyer_names[b]),
                            contacts=c,
                            questions=q,
                            calls=k,
                        )
                        for b, c, q, k in most_engaged(events)
                    ],
                    pass_themes=pass_themes(events, start, end),
                    steps=self._steps(deal.id),
                )
            )
        cards.sort(key=lambda c: (-c.urgency.score, c.deal.name))

        return DigestPayload(
            digest_version=DIGEST_VERSION,
            urgency_version=URGENCY_VERSION,
            week=week,
            now=self.now,
            waiting=waiting,
            seller=seller,
            deals=cards,
            stalled=stalled,
            objections=objections,
        )

    def _render(self, t: Trigger) -> tuple[str, str | None]:
        rendered = render(t.rule_id, self.names.context(t))
        return rendered.wording, rendered.draft

    def _waiting(self, t: Trigger, deal: DealRef) -> Waiting:
        wording, draft = self._render(t)
        p = t.params
        return Waiting(
            deal=deal,
            buyer=BuyerRef(id=t.buyer_id, name=self.names.buyers[t.buyer_id]),
            waiting_for=p["waiting_for"],
            asked=p["asked"],
            since=p["since"],
            hours=p["hours"],
            note=p["note"],
            topic=p["topic"],
            wording=wording,
            draft=draft,
            step_id=self.step_ids.get((t.rule_id, t.deal_id, t.buyer_id)),
            also_waiting_on=self.from_seller.get((t.deal_id, t.buyer_id), []),
        )

    def _seller(self, t: Trigger, deal: DealRef) -> SellerChase:
        wording, draft = self._render(t)
        return SellerChase(
            deal=deal,
            items=[ItemAge(**i) for i in t.params["items"]],
            blockers=[BlockerAge(**b) for b in t.params["blockers"]],
            wording=wording,
            draft=draft,
            step_id=self.step_ids.get((t.rule_id, t.deal_id, None)),
        )

    def _objection(self, t: Trigger, deal: DealRef) -> Objection:
        wording, draft = self._render(t)
        return Objection(
            deal=deal,
            reasons=[PassTheme(**r) for r in t.params["reasons"]],
            wording=wording,
            draft=draft,
        )

    def _steps(self, deal_id: int) -> list[StepRef]:
        """Up to three open steps: the ones the broker took on first, then by rule."""
        rule_order = list(RuleId)
        ordered = sorted(
            self.steps[deal_id],
            key=lambda s: (s.status is not StepStatus.ACCEPTED, rule_order.index(s.rule_id)),
        )
        return [
            StepRef(id=s.id, rule_id=s.rule_id, wording=s.wording, status=s.status)
            for s in ordered[:STEPS_PER_DEAL]
        ]


def _oldest(chase: SellerChase) -> int:
    return max([i.days for i in chase.items] + [b.days for b in chase.blockers])
