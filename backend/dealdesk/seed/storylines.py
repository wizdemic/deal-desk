"""Scripted scenarios on top of the ordinary activity, so every slice-1 feature has something
definite to show: a copy change that clearly worked, one that can't be judged yet, and a
situation for each F2 rule (R1, R3, R5, R7, R8), plus LOIs, a withdrawal and late data.

Each storyline works on deals given a role by `cast`. Casting looks only at your deals' order
and business models, never at the random generator, so every storyline sees the same cast.
Roles that can't be filled (the small world has only four deals of yours) are skipped.
"""

import random
from datetime import datetime, timedelta

from dealdesk.clock import week_start
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import PassReason
from dealdesk.models.simulation import TimelineKind
from dealdesk.seed import catalog
from dealdesk.seed.world import (
    LISTING_V1,
    BuyerSpec,
    DealSpec,
    ScriptItem,
    Storyline,
    World,
    buyer_passes,
    buyer_reaches_out,
    pick_new_signers,
    sign_nda,
)

# Roles in casting order; each takes the next uncast deal of yours with that business model.
ROLES: tuple[tuple[str, BusinessModel], ...] = (
    ("copy_lift", BusinessModel.CONTENT),
    ("copy_too_early", BusinessModel.AGENCY),
    ("email_blast", BusinessModel.SAAS),
    ("unverified_financials", BusinessModel.ECOM),
    ("valuation_pushback", BusinessModel.SAAS),
    ("gone_quiet", BusinessModel.CONTENT),
    ("loi", BusinessModel.ECOM),
    ("loi_falls_through", BusinessModel.AGENCY),
    ("withdrawn", BusinessModel.CONTENT),
)

# Cast deals whose activity stays ordinary, so other storylines may borrow them when no
# uncast deal is left (the small world).
SHAREABLE_ROLES = ("email_blast", "unverified_financials", "valuation_pushback")


def cast(world: World) -> dict[str, DealSpec]:
    """Which of your deals plays each role."""
    roles: dict[str, DealSpec] = {}
    for role, model in ROLES:
        taken = {d.key for d in roles.values()}
        free = [
            d for d in world.deals_of(world.you) if d.business_model is model and d.key not in taken
        ]
        if free:
            roles[role] = free[0]
    return roles


def ordinary_deals(world: World) -> list[DealSpec]:
    """Your deals with no role, or failing that, cast deals that are safe to share."""
    roles = cast(world)
    taken = {d.key for d in roles.values()}
    free = [d for d in world.deals_of(world.you) if d.key not in taken]
    return free or [roles[r] for r in SHAREABLE_ROLES if r in roles]


def at(week: int, day: int, hour: int, minute: int = 0) -> datetime:
    """A moment in a sim week: day 0 is Monday."""
    return week_start(week) + timedelta(days=day, hours=hour, minutes=minute)


class _OnRole(Storyline):
    """A storyline about the deal cast in `role`; it does nothing if the role is empty."""

    role: str = ""

    def deal(self, world: World) -> DealSpec | None:
        return cast(world).get(self.role)

    def prepare(self, world: World, rng: random.Random) -> None:
        if deal := self.deal(world):
            self.set_up(world, deal)

    def script(self, world: World, rng: random.Random) -> None:
        if deal := self.deal(world):
            self.play(world, rng, deal)

    def set_up(self, world: World, deal: DealSpec) -> None:
        pass

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        pass


def _new_copy(world: World, deal: DealSpec, when: datetime, storyline: str) -> None:
    change = catalog.COPY_CHANGES[deal.business_model]
    world.add(
        ScriptItem(
            when,
            TimelineKind.CAMPAIGN_START,
            {
                "deal_key": deal.key,
                "type": "listing_copy",
                "name": "Listing v2",
                "copy": {"headline": change.after},
                "hypothesis": change.hypothesis,
                "expected_metric": "buyer_initiated_contact",
                "expected_direction": "increase",
                "created_by_broker_key": deal.owner_key,
            },
            storyline,
        )
    )


def _stage(world: World, deal: DealSpec, to: DealStage, when: datetime, storyline: str) -> None:
    payload = {"deal_key": deal.key, "to_stage": to.value, "by_broker_key": deal.owner_key}
    world.add(ScriptItem(when, TimelineKind.STAGE_CHANGE, payload, storyline))


def _from_buyer(deal: DealSpec, buyer: BuyerSpec, **payload: object) -> dict[str, object]:
    return {
        "broker_key": deal.owner_key,
        "deal_key": deal.key,
        "buyer_key": buyer.key,
        "channel": "platform",
        "direction": "inbound",
        **payload,
    }


def _to_buyer(deal: DealSpec, buyer: BuyerSpec, **payload: object) -> dict[str, object]:
    return {
        "broker_key": deal.owner_key,
        "deal_key": deal.key,
        "buyer_key": buyer.key,
        "direction": "outbound",
        **payload,
    }


# --- F1: listing copy ------------------------------------------------------------------------

COPY_V2_WEEK = 4  # copy v2 goes live on the Sunday evening before this week
BEFORE_WEEKS = (-1, 0, 1, 2, 3)
AFTER_WEEKS = (4, 5, 6, 7, 8)
CONTACT_SHARE_BEFORE = 0.12
CONTACT_SHARE_AFTER = 0.6


class CopyLift(_OnRole):
    """New copy that clearly worked: the contact rate rises from 12% to 60% of NDAs.

    The deal has no random activity, so the counts are exact. With 25 NDAs per version
    (full size) the two 95% Wilson intervals don't overlap, so F1 can name a winner. The
    small world has too few buyers for that and shows "Not enough evidence yet" instead.
    """

    name = "copy_lift"
    role = "copy_lift"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.scripted_only = True
        deal.headline = catalog.COPY_CHANGES[deal.business_model].before

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        per_version = min(25, (len(world.buyers) - 4) // 2)
        signers = pick_new_signers(world, rng, deal, 2 * per_version)
        _new_copy(world, deal, at(COPY_V2_WEEK, 0, 0) - timedelta(hours=4), self.name)
        versions = (
            (signers[:per_version], BEFORE_WEEKS, CONTACT_SHARE_BEFORE),
            (signers[per_version:], AFTER_WEEKS, CONTACT_SHARE_AFTER),
        )
        for buyers, weeks, share in versions:
            contacted = set(rng.sample(range(len(buyers)), round(len(buyers) * share)))
            for i, buyer in enumerate(buyers):
                # Monday to Wednesday, so a contact always lands inside the simulation.
                signed_at = at(weeks[i % len(weeks)], rng.randint(0, 2), rng.randint(9, 17))
                sign_nda(world, deal, buyer, signed_at, self.name)
                if i in contacted:
                    reach_at = signed_at + timedelta(hours=rng.randint(6, 40))
                    buyer_reaches_out(world, rng, deal, buyer, reach_at, storyline=self.name)


class CopyTooEarly(_OnRole):
    """New copy in week 6 on a slow deal: too few NDAs by week 8 (n < 15) to call it.

    Two scripted NDAs in week 7 make sure v2 has some data, just not enough.
    """

    name = "copy_too_early"
    role = "copy_too_early"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.nda_rate = min(deal.nda_rate, 1.5)
        deal.headline = catalog.COPY_CHANGES[deal.business_model].before

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        _new_copy(world, deal, at(6, 0, 0) - timedelta(hours=4), self.name)
        for buyer in pick_new_signers(world, rng, deal, 2):
            sign_nda(world, deal, buyer, at(7, 1, rng.randint(9, 17)), self.name)


class EmailBlast(_OnRole):
    """A week-3 email to 12 buyers not yet on the deal; 3 sign the NDA and 1 gets in touch."""

    name = "email_blast"
    role = "email_blast"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.nda_rate = min(deal.nda_rate, 2.0)  # leaves 12 buyers to email in week 3

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        sent_at = at(3, 1, 10)
        recipients = pick_new_signers(world, rng, deal, 12)
        world.add(
            ScriptItem(
                sent_at,
                TimelineKind.CAMPAIGN_START,
                {
                    "deal_key": deal.key,
                    "type": "email_blast",
                    "name": "Week 3 email to active buyers",
                    "segment": {
                        "description": f"Buyers active on other {deal.business_model} deals"
                    },
                    "hypothesis": "Emailing buyers already active on similar deals will bring "
                    "more NDAs than the listing alone.",
                    "expected_metric": "nda_signed",
                    "expected_direction": "increase",
                    "created_by_broker_key": deal.owner_key,
                    "one_off": True,
                    "recipient_buyer_keys": [b.key for b in recipients],
                },
                self.name,
            )
        )
        for i, buyer in enumerate(recipients[:3]):
            signed_at = sent_at + timedelta(hours=rng.randint(4, 72))
            sign_nda(world, deal, buyer, signed_at, self.name)
            if i == 0:
                reach_at = signed_at + timedelta(hours=rng.randint(6, 30))
                buyer_reaches_out(world, rng, deal, buyer, reach_at, storyline=self.name)


# --- F2: seller-side problems ----------------------------------------------------------------


def _passes_in_a_row(
    world: World,
    rng: random.Random,
    deal: DealSpec,
    weeks: tuple[int, ...],
    reason: PassReason,
    storyline: str,
) -> None:
    """One new buyer a week signs on Monday and passes for `reason` midweek."""
    for week, buyer in zip(weeks, pick_new_signers(world, rng, deal, len(weeks)), strict=False):
        signed_at = at(week, 0, rng.randint(9, 12))
        sign_nda(world, deal, buyer, signed_at, storyline)
        passed_at = at(week, 2, rng.randint(9, 17))
        buyer_passes(world, rng, deal, buyer, passed_at, storyline, reason)


class UnverifiedFinancials(_OnRole):
    """R3 and R5 together: the seller never sends the P&L, and in weeks 4-6 three buyers pass
    because the financials can't be verified (the SPEC §9 e-commerce scenario)."""

    name = "unverified_financials"
    role = "unverified_financials"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.withheld_items = {catalog.PNL[0]}

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        reason = PassReason.FINANCIALS_UNVERIFIED
        _passes_in_a_row(world, rng, deal, (4, 5, 6), reason, self.name)


class ValuationPushback(_OnRole):
    """R5: three buyers pass on price in weeks 2-4, 14 days apart end to end."""

    name = "valuation_pushback"
    role = "valuation_pushback"

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        _passes_in_a_row(world, rng, deal, (2, 3, 4), PassReason.VALUATION, self.name)


class GoneQuiet(_OnRole):
    """R7: no new NDAs from week 5 on, so by week 7 the deal has had 14 quiet days."""

    name = "gone_quiet"
    role = "gone_quiet"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.quiet_weeks = set(range(5, world.weeks + 1))


# --- deal outcomes ---------------------------------------------------------------------------


def _courtship(
    world: World,
    rng: random.Random,
    deal: DealSpec,
    start_week: int,
    offer_share: float,
    storyline: str,
) -> tuple[BuyerSpec, datetime] | None:
    """A buyer signs, asks, talks to the broker and makes an LOI-level offer two weeks later.

    Returns the buyer and when the offer came in, or None if no buyer was left to sign.
    """
    signers = pick_new_signers(world, rng, deal, 1)
    if not signers:
        return None
    buyer = signers[0]
    sign_nda(world, deal, buyer, at(start_week, 0, 10), storyline)
    topic = rng.choice(("margin", "owner hours"))
    world.add_event(
        at(start_week, 1, 11),
        storyline,
        **_from_buyer(
            deal,
            buyer,
            type="diligence_question",
            note=rng.choice(catalog.QUESTIONS[topic]),
            details={"topic": topic},
        ),
    )
    world.add_event(
        at(start_week, 1, 15),
        storyline,
        **_to_buyer(
            deal, buyer, type="message", channel="platform", note=catalog.BROKER_REPLIES[0]
        ),
    )
    world.add_event(
        at(start_week + 1, 2, 14), storyline, **_to_buyer(deal, buyer, type="call", channel="phone")
    )
    offered_at = at(start_week + 2, 3, 16)
    amount = round(deal.asking_price * offer_share, -3)
    world.add_event(
        offered_at,
        storyline,
        **_from_buyer(deal, buyer, type="offer", details={"amount": int(amount), "loi": True}),
    )
    return buyer, offered_at


class Loi(_OnRole):
    """An LOI signed in week 4 that holds: the deal moves to due diligence in week 7."""

    name = "loi"
    role = "loi"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.quiet_weeks = set(range(5, world.weeks + 1))  # off the market under LOI

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        if _courtship(world, rng, deal, 2, 0.92, self.name):
            _stage(world, deal, DealStage.LOI, at(4, 4, 11), self.name)
            _stage(world, deal, DealStage.DD, at(7, 0, 10), self.name)


class LoiFallsThrough(_OnRole):
    """An LOI in week 2 that the buyer pulls in week 5. The deal goes back to live that week
    and new NDAs resume in week 6; a lower backup offer from week 2 is still on file."""

    name = "loi_falls_through"
    role = "loi_falls_through"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.quiet_weeks = {3, 4, 5}

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        courted = _courtship(world, rng, deal, 0, 0.9, self.name)
        if not courted:
            return
        buyer, offered_at = courted
        for backup in pick_new_signers(world, rng, deal, 1):
            sign_nda(world, deal, backup, at(0, 2, 10), self.name)
            amount = int(round(deal.asking_price * 0.8, -3))
            world.add_event(
                offered_at - timedelta(days=1),
                self.name,
                **_from_buyer(deal, backup, type="offer", details={"amount": amount}),
            )
        _stage(world, deal, DealStage.LOI, at(2, 4, 11), self.name)
        buyer_passes(
            world, rng, deal, buyer, at(5, 2, 10), self.name, PassReason.CUSTOMER_CONCENTRATION
        )
        _stage(world, deal, DealStage.LIVE, at(5, 3, 9), self.name)


class Withdrawn(_OnRole):
    """The seller withdraws in week 4; the listing comes down the same day."""

    name = "withdrawn"
    role = "withdrawn"

    def set_up(self, world: World, deal: DealSpec) -> None:
        deal.quiet_weeks = set(range(4, world.weeks + 1))

    def play(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        when = at(4, 1, 11)
        world.add_event(
            when,
            self.name,
            broker_key=deal.owner_key,
            deal_key=deal.key,
            type="note",
            note="Seller withdrew the listing to focus on growing the business this year.",
        )
        _stage(world, deal, DealStage.WITHDRAWN, when, self.name)
        payload = {"deal_key": deal.key, "name": LISTING_V1}
        world.add(ScriptItem(when, TimelineKind.CAMPAIGN_END, payload, self.name))


# --- F2: buyer-side situations ---------------------------------------------------------------

UNANSWERED_PER_WEEK = 2
COMMITMENT = "Good question. I'll get the figures from the seller and send them by Friday."


class UnansweredBuyers(Storyline):
    """R1: every week two new buyers on your deals write early in the week and get no reply,
    so they've waited over 48 hours by the digest. In week 2 you also promise a buyer
    something and don't deliver (an open broker commitment)."""

    name = "unanswered_buyers"

    def script(self, world: World, rng: random.Random) -> None:
        pool = ordinary_deals(world)
        for week in range(1, world.weeks + 1):
            for deal in rng.sample(pool, min(UNANSWERED_PER_WEEK, len(pool))):
                for buyer in pick_new_signers(world, rng, deal, 1):
                    signed_at = at(week, 0, rng.randint(9, 12))
                    sign_nda(world, deal, buyer, signed_at, self.name)
                    reach_at = signed_at + timedelta(hours=rng.randint(6, 30))
                    buyer_reaches_out(
                        world, rng, deal, buyer, reach_at, reply=False, storyline=self.name
                    )
        if world.weeks >= 2 and pool:
            self._open_commitment(world, rng, pool[0])

    def _open_commitment(self, world: World, rng: random.Random, deal: DealSpec) -> None:
        for buyer in pick_new_signers(world, rng, deal, 1):
            sign_nda(world, deal, buyer, at(2, 0, 9), self.name)
            topic = rng.choice(("margin", "owner hours"))
            world.add_event(
                at(2, 0, 14),
                self.name,
                **_from_buyer(
                    deal,
                    buyer,
                    type="diligence_question",
                    note=rng.choice(catalog.QUESTIONS[topic]),
                    details={"topic": topic},
                ),
            )
            replied_at = at(2, 0, 17)
            for kind in ("message", "open_ask_on_broker"):
                world.add_event(
                    replied_at,
                    self.name,
                    **_to_buyer(deal, buyer, type=kind, channel="platform", note=COMMITMENT),
                )


class Collision(Storyline):
    """R8: in week 3 a colleague and you both pitch the same buyer, on different deals."""

    name = "collision"

    def script(self, world: World, rng: random.Random) -> None:
        pool = ordinary_deals(world)
        if len(world.brokers) < 2 or not pool:
            return
        theirs, yours = world.deals_of(world.brokers[1])[0], rng.choice(pool)
        candidates = [
            b
            for b in world.buyers
            if (b.key, theirs.key) not in world.signed and (b.key, yours.key) not in world.signed
        ]
        if not candidates:
            return
        buyer = rng.choice(candidates)
        pitch = "Thought this one might fit what you're looking for. Happy to share the numbers."
        for deal, when in ((theirs, at(3, 1, 10)), (yours, at(3, 3, 15))):
            world.add_event(
                when,
                self.name,
                **_to_buyer(deal, buyer, type="message", channel="email", note=pitch),
            )


class LateArrivals(Storyline):
    """Things logged after the week they happened in, so the digest shows a late-data banner:
    a week-3 call logged the next Tuesday, and a week-6 chat message that arrives on Monday."""

    name = "late_arrivals"

    def script(self, world: World, rng: random.Random) -> None:
        pool = ordinary_deals(world)
        if not pool:
            return
        call_deal, chat_deal = rng.choice(pool), rng.choice(pool)
        for buyer in pick_new_signers(world, rng, call_deal, 1):
            sign_nda(world, call_deal, buyer, at(3, 0, 10), self.name)
            world.add_event(
                at(3, 3, 15),
                self.name,
                released=at(4, 1, 10),
                **_to_buyer(call_deal, buyer, type="call", channel="phone"),
            )
        for buyer in pick_new_signers(world, rng, chat_deal, 1):
            sign_nda(world, chat_deal, buyer, at(6, 0, 10), self.name)
            topic = rng.choice(("margin", "owner hours"))
            world.add_event(
                at(6, 4, 18),
                self.name,
                released=at(7, 0, 9),
                **_from_buyer(
                    chat_deal,
                    buyer,
                    type="diligence_question",
                    channel="whatsapp",
                    note=rng.choice(catalog.QUESTIONS[topic]),
                    details={"topic": topic},
                ),
            )


def default_storylines() -> list[Storyline]:
    return [
        CopyLift(),
        CopyTooEarly(),
        EmailBlast(),
        UnverifiedFinancials(),
        ValuationPushback(),
        GoneQuiet(),
        Loi(),
        LoiFallsThrough(),
        Withdrawn(),
        UnansweredBuyers(),
        Collision(),
        LateArrivals(),
    ]
