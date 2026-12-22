"""Builds the simulated world as plain data: people, deals, and a script of what happens.

Nothing here touches the database, so the whole world can be built and checked in tests.
`load.py` writes it to the database later. The same seed always gives the same world: every
random choice comes from one `random.Random(seed)`, and nothing reads the real clock.

References between things use stable keys (a deal's slug, "buyer-07", "broker-1"), because
database ids don't exist yet. Script payloads say `deal_key`, `buyer_key`, ...; the loader
swaps each for the matching id.
"""

import math
import random
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import product

from dealdesk.clock import week_start
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import PassReason
from dealdesk.models.simulation import TimelineKind
from dealdesk.seed import catalog

HISTORY_WEEKS = (-1, 0)  # two weeks before week 1 (SIM_START), so deals don't start empty
LISTING_V1 = "Listing v1"  # every deal's first listing copy, live before the history weeks


@dataclass(frozen=True)
class Size:
    deals_per_broker: tuple[int, ...]  # yours first, then each colleague's
    buyers: int
    nda_scale: float  # multiplies each deal's NDA rate, so the buyer pool doesn't run dry


FULL = Size(deals_per_broker=(20, 10, 10), buyers=60, nda_scale=1.0)
SMALL = Size(deals_per_broker=(4, 2, 2), buyers=24, nda_scale=0.3)


@dataclass
class BrokerSpec:
    key: str
    name: str
    email: str


@dataclass
class BuyerSpec:
    key: str
    display_name: str


@dataclass
class DealSpec:
    key: str  # the slug
    name: str
    niche: str
    owner_key: str
    business_model: BusinessModel
    asking_price: int
    ttm_revenue: int
    ttm_profit: int
    stage: DealStage = DealStage.LIVE
    nda_rate: float = 2.0  # average NDAs signed per week
    headline: str = ""  # the listing headline of copy v1
    # Knobs for storylines: weeks with no ordinary activity, or none at all, and checklist
    # items the seller never sends.
    quiet_weeks: set[int] = field(default_factory=set)
    scripted_only: bool = False
    withheld_items: set[str] = field(default_factory=set)


@dataclass
class ScriptItem:
    release_at: datetime
    kind: TimelineKind
    payload: dict[str, object]
    storyline: str | None = None  # which storyline added it, for tests; not stored


@dataclass
class World:
    weeks: int
    brokers: list[BrokerSpec]
    buyers: list[BuyerSpec]
    deals: list[DealSpec]
    script: list[ScriptItem] = field(default_factory=list)
    signed: set[tuple[str, str]] = field(default_factory=set)  # (buyer_key, deal_key) NDAs

    @property
    def you(self) -> BrokerSpec:
        return self.brokers[0]

    @property
    def end(self) -> datetime:
        """The first instant after the simulation: nothing happens from here on."""
        return week_start(self.weeks + 1)

    def deals_of(self, broker: BrokerSpec) -> list[DealSpec]:
        return [d for d in self.deals if d.owner_key == broker.key]

    def add(self, item: ScriptItem) -> None:
        if item.release_at < self.end:
            self.script.append(item)

    def add_event(
        self,
        at: datetime,
        storyline: str | None = None,
        released: datetime | None = None,
        **payload: object,
    ) -> None:
        """Schedule an event that happens at `at` (and arrives at `released`, if later)."""
        payload["occurred_at"] = at.isoformat()
        self.add(ScriptItem(released or at, TimelineKind.EVENT, payload, storyline))


class Storyline:
    """A scripted scenario. `prepare` runs before ordinary activity, `script` after it."""

    name: str = ""

    def prepare(self, world: World, rng: random.Random) -> None:
        pass

    def script(self, world: World, rng: random.Random) -> None:
        pass


def build_world(
    seed: int = 42, weeks: int = 8, size: Size = FULL, storylines: Sequence[Storyline] = ()
) -> World:
    rng = random.Random(seed)
    world = World(
        weeks=weeks,
        brokers=_brokers(len(size.deals_per_broker)),
        buyers=_buyers(rng, size.buyers),
        deals=[],
    )
    world.deals = _deals(rng, world, size)
    for storyline in storylines:
        storyline.prepare(world, rng)
    for deal in world.deals:
        _listing_v1(world, deal)
        _checklist_activity(world, rng, deal)
        for week in (*HISTORY_WEEKS, *range(1, weeks + 1)):
            if not deal.scripted_only and week not in deal.quiet_weeks:
                _week_of_activity(world, rng, deal, week)
    for storyline in storylines:
        storyline.script(world, rng)
    _requested_for(world)
    world.script.sort(key=lambda item: item.release_at)  # stable: same-time order is kept
    return world


def _requested_for(world: World) -> None:
    """Say which buyers each checklist request is for: those who had asked a diligence
    question on the deal by the time it was requested. Draws no random numbers, so the rest
    of the world is the same as without it."""
    asked: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    for item in world.script:
        p = item.payload
        if (
            item.kind is TimelineKind.EVENT
            and p.get("type") == "diligence_question"
            and p.get("direction") == "inbound"
            and p.get("deal_key")
            and p.get("buyer_key")
        ):
            asked[p["deal_key"]].append((datetime.fromisoformat(p["occurred_at"]), p["buyer_key"]))
    for item in world.script:
        p = item.payload
        if item.kind is TimelineKind.CHECKLIST_UPDATE and p["status"] == "requested":
            buyers = {b for at, b in asked[p["deal_key"]] if at < item.release_at}
            if buyers:
                p["for_buyer_keys"] = sorted(buyers)


# --- people and deals ------------------------------------------------------------------------


def _brokers(count: int) -> list[BrokerSpec]:
    return [
        BrokerSpec(key=f"broker-{i + 1}", name=name, email=email)
        for i, (name, email) in enumerate(catalog.BROKERS[:count])
    ]


def _buyers(rng: random.Random, count: int) -> list[BuyerSpec]:
    pairs = product(catalog.BUYER_FIRST_NAMES, catalog.BUYER_SURNAMES)
    names = [f"{first} {last}" for first, last in pairs]
    rng.shuffle(names)
    return [
        BuyerSpec(key=f"buyer-{i + 1:02d}", display_name=n) for i, n in enumerate(names[:count])
    ]


def _deals(rng: random.Random, world: World, size: Size) -> list[DealSpec]:
    models = list(BusinessModel)
    # Every (prefix, niche) pair per model, shuffled; each deal takes the next one, so names
    # never repeat. Suffixes differ between models, so names are unique across models too.
    unused = {m: _name_pairs(rng, m) for m in models}
    deals: list[DealSpec] = []
    for broker, count in zip(world.brokers, size.deals_per_broker, strict=True):
        for _ in range(count):
            model = models[len(deals) % len(models)]  # take turns, so models spread evenly
            prefix, (niche, suffix) = unused[model].pop()
            name = f"{prefix} {suffix}"
            asking = rng.randrange(100_000, 500_001, 5_000)
            profit = round(asking / rng.uniform(2.5, 4.5), -3)
            revenue = round(profit / rng.uniform(0.15, 0.45), -3)
            deals.append(
                DealSpec(
                    key=_slug(name),
                    name=name,
                    niche=niche,
                    owner_key=broker.key,
                    business_model=model,
                    asking_price=asking,
                    ttm_revenue=int(revenue),
                    ttm_profit=int(profit),
                    nda_rate=rng.uniform(1.0, 3.5) * size.nda_scale,
                    headline=f"{niche[0].upper()}{niche[1:]} for sale",
                )
            )
    return deals


def _name_pairs(rng: random.Random, model: BusinessModel) -> list[tuple[str, tuple[str, str]]]:
    pairs = list(product(catalog.NAME_PREFIXES, catalog.NICHES[model]))
    rng.shuffle(pairs)
    return pairs


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# --- ordinary activity -----------------------------------------------------------------------

TOPICS: dict[BusinessModel, tuple[str, ...]] = {
    BusinessModel.ECOM: ("inventory", "supplier", "refund", "margin", "ad spend"),
    BusinessModel.SAAS: ("churn", "mrr", "cac"),
    BusinessModel.CONTENT: ("traffic", "owner hours", "margin"),
    BusinessModel.AGENCY: ("staff", "owner hours", "margin"),
}

PASS_REASONS: dict[BusinessModel, tuple[PassReason, ...]] = {
    BusinessModel.ECOM: (
        PassReason.VALUATION,
        PassReason.FINANCIALS_UNVERIFIED,
        PassReason.SUPPLIER_DEPENDENCE,
        PassReason.DEAL_SIZE,
    ),
    BusinessModel.SAAS: (
        PassReason.VALUATION,
        PassReason.CUSTOMER_CONCENTRATION,
        PassReason.DECLINING_TREND,
        PassReason.TIMING,
    ),
    BusinessModel.CONTENT: (
        PassReason.VALUATION,
        PassReason.DECLINING_TREND,
        PassReason.MODEL_OR_NICHE_FIT,
    ),
    BusinessModel.AGENCY: (
        PassReason.VALUATION,
        PassReason.OWNER_DEPENDENCE,
        PassReason.CUSTOMER_CONCENTRATION,
    ),
}

CONTACT_SHARE = 0.3  # NDA signers who reach out first (SPEC §1: the buyers worth time)
CALL_AFTER_CONTACT = 0.45
OFFER_AFTER_CALL = 0.2
PASS_AFTER_CALL = 0.35
PASS_WITHOUT_CONTACT = 0.15


def _week_of_activity(world: World, rng: random.Random, deal: DealSpec, week: int) -> None:
    """One week of NDAs on a deal, and the conversations that follow from them."""
    for buyer in pick_new_signers(world, rng, deal, _poisson(rng, deal.nda_rate)):
        signed_at = moment_in_week(rng, week)
        sign_nda(world, deal, buyer, signed_at)
        if rng.random() < CONTACT_SHARE:
            buyer_reaches_out(world, rng, deal, buyer, signed_at + _hours(rng, 6, 72))
        elif rng.random() < PASS_WITHOUT_CONTACT:
            buyer_passes(world, rng, deal, buyer, signed_at + _hours(rng, 48, 240))


def pick_new_signers(
    world: World, rng: random.Random, deal: DealSpec, count: int
) -> list[BuyerSpec]:
    """Buyers who haven't signed this deal's NDA yet, chosen at random."""
    candidates = [b for b in world.buyers if (b.key, deal.key) not in world.signed]
    return rng.sample(candidates, min(count, len(candidates)))


def sign_nda(
    world: World, deal: DealSpec, buyer: BuyerSpec, at: datetime, storyline: str | None = None
) -> None:
    world.signed.add((buyer.key, deal.key))
    world.add_event(
        at,
        storyline,
        broker_key=deal.owner_key,
        deal_key=deal.key,
        buyer_key=buyer.key,
        type="nda_signed",
        channel="platform",
        direction="inbound",
    )


def buyer_reaches_out(
    world: World,
    rng: random.Random,
    deal: DealSpec,
    buyer: BuyerSpec,
    at: datetime,
    *,
    reply: bool = True,
    storyline: str | None = None,
) -> None:
    """A buyer starts a conversation; the broker replies, and it may lead to a call."""
    wants_call = rng.random() < 0.25
    if wants_call:
        world.add_event(
            at,
            storyline,
            **_from_buyer(deal, buyer),
            type="call_requested",
            note=rng.choice(catalog.CALL_REQUESTS),
        )
    else:
        topic = rng.choice(TOPICS[deal.business_model])
        world.add_event(
            at,
            storyline,
            **_from_buyer(deal, buyer),
            type="diligence_question",
            note=rng.choice(catalog.QUESTIONS[topic]),
            details={"topic": topic},
        )
    if not reply:
        return
    replied_at = at + _hours(rng, 2, 30)
    world.add_event(
        replied_at,
        storyline,
        broker_key=deal.owner_key,
        deal_key=deal.key,
        buyer_key=buyer.key,
        type="message",
        channel="platform",
        direction="outbound",
        note=rng.choice(catalog.BROKER_REPLIES),
    )
    if wants_call or rng.random() < CALL_AFTER_CONTACT:
        call_at = replied_at + _hours(rng, 24, 96)
        world.add_event(
            call_at,
            storyline,
            broker_key=deal.owner_key,
            deal_key=deal.key,
            buyer_key=buyer.key,
            type="call",
            channel="phone",
            direction="outbound",
        )
        roll = rng.random()
        if roll < OFFER_AFTER_CALL:
            amount = round(deal.asking_price * rng.uniform(0.8, 0.95), -3)
            world.add_event(
                call_at + _hours(rng, 48, 168),
                storyline,
                **_from_buyer(deal, buyer),
                type="offer",
                details={"amount": int(amount)},
            )
        elif roll < OFFER_AFTER_CALL + PASS_AFTER_CALL:
            buyer_passes(world, rng, deal, buyer, call_at + _hours(rng, 48, 168), storyline)


def buyer_passes(
    world: World,
    rng: random.Random,
    deal: DealSpec,
    buyer: BuyerSpec,
    at: datetime,
    storyline: str | None = None,
    reason: PassReason | None = None,
) -> None:
    reason = reason or rng.choice(PASS_REASONS[deal.business_model])
    world.add_event(
        at,
        storyline,
        **_from_buyer(deal, buyer),
        type="pass",
        pass_reason=reason.value,
        note=rng.choice(catalog.PASSES[reason]),
    )


def _from_buyer(deal: DealSpec, buyer: BuyerSpec) -> dict[str, object]:
    return {
        "broker_key": deal.owner_key,
        "deal_key": deal.key,
        "buyer_key": buyer.key,
        "channel": "platform",
        "direction": "inbound",
    }


def _listing_v1(world: World, deal: DealSpec) -> None:
    """The copy each deal was listed with, before the history weeks begin."""
    world.add(
        ScriptItem(
            week_start(HISTORY_WEEKS[0]),
            TimelineKind.CAMPAIGN_START,
            {
                "deal_key": deal.key,
                "type": "listing_copy",
                "name": LISTING_V1,
                "copy": {"headline": deal.headline},
                "hypothesis": "Baseline listing copy.",
                "expected_metric": "buyer_initiated_contact",
                "expected_direction": "increase",
                "created_by_broker_key": deal.owner_key,
            },
        )
    )


def _checklist_activity(world: World, rng: random.Random, deal: DealSpec) -> None:
    """In week 1 the broker requests the first three items; most arrive within three weeks."""
    requested_at = week_start(1) + timedelta(hours=10)
    for key, _label in catalog.CHECKLISTS[deal.business_model][:3]:
        world.add(_checklist(deal, key, "requested", requested_at))
        if rng.random() < 0.85 and key not in deal.withheld_items:
            received_at = requested_at + _hours(rng, 48, 21 * 24)
            world.add(_checklist(deal, key, "received", received_at))


def _checklist(deal: DealSpec, key: str, status: str, at: datetime) -> ScriptItem:
    return ScriptItem(
        at,
        TimelineKind.CHECKLIST_UPDATE,
        {"deal_key": deal.key, "key": key, "status": status},
    )


# --- time and chance -------------------------------------------------------------------------


def moment_in_week(rng: random.Random, week: int) -> datetime:
    """A working-hours moment, Monday to Friday, in the given sim week."""
    return week_start(week) + timedelta(
        days=rng.randint(0, 4), hours=rng.randint(9, 17), minutes=rng.randrange(0, 60, 5)
    )


def _hours(rng: random.Random, low: int, high: int) -> timedelta:
    return timedelta(hours=rng.randint(low, high))


def _poisson(rng: random.Random, rate: float) -> int:
    """A random count with the given average (Knuth's method; fine for small rates)."""
    limit, count, running = math.exp(-rate), 0, 1.0
    while True:
        running *= rng.random()
        if running <= limit:
            return count
        count += 1
