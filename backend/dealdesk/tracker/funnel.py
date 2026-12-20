"""F1 funnel arithmetic: who reached which stage, per copy version or campaign (SPEC F1).

Pure functions over plain data, so every definition can be tested without a database: the API
loads events, campaigns and touches, and this module does the counting. Nothing here is stored;
results are recomputed on every request and carry FUNNEL_VERSION, so a number can always be
traced to the definitions that produced it. Bump the version whenever a definition changes.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from math import sqrt

from dealdesk.models.campaign import ExpectedDirection, FunnelMetric
from dealdesk.models.events import Direction, EventType, PassReason

FUNNEL_VERSION = 1

# A buyer-initiated contact: one of these, inbound, with no broker outbound to that buyer on
# that deal in the previous 7 days (SPEC F1).
CONTACT_TYPES = frozenset(
    {
        EventType.MESSAGE,
        EventType.DILIGENCE_QUESTION,
        EventType.CALL_REQUESTED,
        EventType.OPEN_ASK_ON_BROKER,
    }
)
QUIET_BEFORE_CONTACT = timedelta(days=7)
CALL_TYPES = frozenset({EventType.CALL, EventType.MEETING})  # a call held, either direction

MIN_N = 15  # fewer NDAs than this in either version: "Not enough evidence yet"
MIN_RUN = timedelta(days=3)  # a version live for less: "Too short to judge"
Z_95 = 1.959964  # two-sided 95% for the Wilson interval

# The stages after the NDA, in funnel order. Their rates are "share of NDAs" (or of buyers
# touched, for a campaign), so each one can get an interval.
LATER_STAGES = (FunnelMetric.BUYER_INITIATED_CONTACT, FunnelMetric.CALL_HELD, FunnelMetric.OFFER)


@dataclass(frozen=True)
class Activity:
    """The parts of one event that the funnel reads. Events without a buyer never count."""

    at: datetime  # occurred_at: when it happened, not when it reached Dealdesk
    buyer_id: int
    type: EventType
    direction: Direction | None = None
    pass_reason: PassReason | None = None


@dataclass(frozen=True)
class Interval:
    low: float
    high: float

    def overlaps(self, other: "Interval") -> bool:
        return self.low <= other.high and other.low <= self.high


def wilson(hits: int, n: int) -> Interval | None:
    """95% Wilson score interval for hits/n; None when n is 0 (no rate to estimate).

    Chosen over the textbook p ± 1.96·√(p(1-p)/n) because that one breaks at small n and at
    rates near 0 or 1, which is exactly where a weekly deal funnel lives.
    """
    if n == 0:
        return None
    p = hits / n
    denominator = 1 + Z_95**2 / n
    centre = (p + Z_95**2 / (2 * n)) / denominator
    margin = Z_95 * sqrt(p * (1 - p) / n + Z_95**2 / (4 * n**2)) / denominator
    return Interval(max(0.0, centre - margin), min(1.0, centre + margin))


# --- one buyer's path ------------------------------------------------------------------------


@dataclass(frozen=True)
class Journey:
    """When one buyer first reached each stage, counting only activity from `since` on."""

    buyer_id: int
    since: datetime
    reached: dict[FunnelMetric, datetime]
    pass_reason: PassReason | None  # the first pass from `since` on, if any


def journey(buyer_id: int, activities: Sequence[Activity], since: datetime) -> Journey:
    """Walk one buyer's activity on one deal (any order) and note each stage's first time.

    The quiet-window check looks at outbound activity from before `since` too: a broker
    message the day before the NDA still means the buyer's next message is a reply.
    """
    ordered = sorted((a for a in activities if a.buyer_id == buyer_id), key=lambda a: a.at)
    reached: dict[FunnelMetric, datetime] = {}
    pass_reason = None
    last_outbound: datetime | None = None
    for a in ordered:
        if a.at >= since:
            if a.type is EventType.NDA_SIGNED:
                reached.setdefault(FunnelMetric.NDA_SIGNED, a.at)
            elif a.type in CONTACT_TYPES and a.direction is Direction.INBOUND:
                if last_outbound is None or a.at - last_outbound > QUIET_BEFORE_CONTACT:
                    reached.setdefault(FunnelMetric.BUYER_INITIATED_CONTACT, a.at)
            elif a.type in CALL_TYPES:
                reached.setdefault(FunnelMetric.CALL_HELD, a.at)
            elif a.type is EventType.OFFER:
                reached.setdefault(FunnelMetric.OFFER, a.at)
            elif a.type is EventType.PASS and pass_reason is None:
                pass_reason = a.pass_reason
        if a.direction is Direction.OUTBOUND:
            last_outbound = a.at
    return Journey(buyer_id, since, reached, pass_reason)


# --- a group of buyers -----------------------------------------------------------------------


@dataclass(frozen=True)
class Stage:
    count: int
    rate: float | None  # count / n; None when n is 0
    interval: Interval | None


@dataclass(frozen=True)
class Funnel:
    """Stage counts for one group of buyers: a copy version's NDA signers, or a campaign's
    touched buyers. `n` is the group's size and every rate's denominator."""

    n: int
    stages: dict[FunnelMetric, Stage]
    pass_reasons: Counter[PassReason] = field(default_factory=Counter)


def funnel(journeys: Iterable[Journey], stages: Sequence[FunnelMetric] = LATER_STAGES) -> Funnel:
    group = list(journeys)
    n = len(group)
    counted = {}
    for metric in stages:
        hits = sum(1 for j in group if metric in j.reached)
        counted[metric] = Stage(hits, hits / n if n else None, wilson(hits, n))
    reasons = Counter(j.pass_reason for j in group if j.pass_reason is not None)
    return Funnel(n, counted, reasons)


# --- listing copy versions -------------------------------------------------------------------


@dataclass(frozen=True)
class Version:
    """One listing copy campaign: live from `started_at` until `ended_at` (None: still live)."""

    campaign_id: int
    started_at: datetime
    ended_at: datetime | None


@dataclass(frozen=True)
class VersionFunnel:
    version: Version
    live_for: timedelta  # until it ended, or until `now` if still live
    too_short: bool
    ndas_per_week: float
    funnel: Funnel


@dataclass(frozen=True)
class CopyFunnels:
    versions: list[VersionFunnel]  # oldest first
    unattributed_ndas: int  # signed while no copy version was live (shouldn't happen)


@dataclass(frozen=True)
class SignedNda:
    buyer_id: int
    at: datetime
    campaign_id: int | None  # the copy version live at signing; None if none was


def assign_ndas(versions: Sequence[Version], activities: Sequence[Activity]) -> list[SignedNda]:
    """Each buyer's first NDA on the deal, and the copy version it belongs to, oldest first.

    An NDA belongs to the version live when it was signed (SPEC F1). Windows are half-open,
    [started_at, ended_at), so an NDA signed at the moment of a switch belongs to the new copy.
    A buyer's first NDA on the deal is the one that counts. The funnels and the weekly chart
    both use this, so they can never disagree about where an NDA went.
    """
    ordered = sorted(versions, key=lambda v: v.started_at)
    first_nda: dict[int, datetime] = {}
    for a in sorted(activities, key=lambda a: a.at):
        if a.type is EventType.NDA_SIGNED:
            first_nda.setdefault(a.buyer_id, a.at)
    signed = []
    for buyer_id, at in first_nda.items():
        live = next((v for v in ordered if _live_at(v, at)), None)
        signed.append(SignedNda(buyer_id, at, live.campaign_id if live else None))
    return signed


def copy_funnels(
    versions: Sequence[Version], activities: Sequence[Activity], now: datetime
) -> CopyFunnels:
    """Split a deal's NDA signers between its copy versions, then follow each signer onward:
    a buyer's later stages follow their NDA's version (SPEC F1)."""
    ordered = sorted(versions, key=lambda v: v.started_at)
    signers: dict[int, list[Journey]] = {v.campaign_id: [] for v in ordered}
    unattributed = 0
    for nda in assign_ndas(ordered, activities):
        if nda.campaign_id is None:
            unattributed += 1
        else:
            signers[nda.campaign_id].append(journey(nda.buyer_id, activities, nda.at))

    results = []
    for v in ordered:
        live_for = (v.ended_at or now) - v.started_at
        group = signers[v.campaign_id]
        weeks = live_for / timedelta(weeks=1)
        results.append(
            VersionFunnel(
                version=v,
                live_for=live_for,
                too_short=live_for < MIN_RUN,
                ndas_per_week=len(group) / weeks if weeks > 0 else 0.0,
                funnel=funnel(group),
            )
        )
    return CopyFunnels(results, unattributed)


def _live_at(version: Version, moment: datetime) -> bool:
    return version.started_at <= moment and (version.ended_at is None or moment < version.ended_at)


# --- verdict: a version against the one before it ---------------------------------------------


class Verdict(StrEnum):
    TOO_SHORT = "too_short"  # either version ran under 3 days
    NOT_A_RATE = "not_a_rate"  # NDA hypotheses: compare NDAs per week by eye, no interval
    NOT_ENOUGH_EVIDENCE = "not_enough_evidence"  # n < 15 in either, or the intervals overlap
    CLEARLY_HIGHER = "clearly_higher"
    CLEARLY_LOWER = "clearly_lower"


@dataclass(frozen=True)
class Comparison:
    metric: FunnelMetric
    verdict: Verdict
    # Whether a clear change went the way the hypothesis expected; None unless clear.
    as_expected: bool | None


def compare(
    before: VersionFunnel,
    after: VersionFunnel,
    metric: FunnelMetric,
    direction: ExpectedDirection,
) -> Comparison:
    """Is `after` clearly different from `before` on `metric`? A hint, never the conclusion:
    the broker still ticks the confounders and closes the hypothesis."""

    def result(verdict: Verdict, as_expected: bool | None = None) -> Comparison:
        return Comparison(metric, verdict, as_expected)

    if before.too_short or after.too_short:
        return result(Verdict.TOO_SHORT)
    if metric is FunnelMetric.NDA_SIGNED:
        return result(Verdict.NOT_A_RATE)
    old, new = before.funnel, after.funnel
    if old.n < MIN_N or new.n < MIN_N:
        return result(Verdict.NOT_ENOUGH_EVIDENCE)
    old_interval, new_interval = old.stages[metric].interval, new.stages[metric].interval
    assert old_interval is not None and new_interval is not None  # n >= MIN_N > 0
    if old_interval.overlaps(new_interval):
        return result(Verdict.NOT_ENOUGH_EVIDENCE)
    higher = new_interval.low > old_interval.high
    return result(
        Verdict.CLEARLY_HIGHER if higher else Verdict.CLEARLY_LOWER,
        higher == (direction is ExpectedDirection.INCREASE),
    )


# --- other campaigns and attribution ---------------------------------------------------------


@dataclass(frozen=True)
class TouchAt:
    """A buyer reached by a campaign: a Touch row, or an event logged against the campaign."""

    campaign_id: int
    buyer_id: int
    at: datetime


def campaign_funnel(
    campaign_id: int, touches: Sequence[TouchAt], activities: Sequence[Activity]
) -> Funnel:
    """For email blasts, posts and outreach: n is the buyers the campaign touched, and each
    one's stages count from their first touch on (NDA included, since the NDA is often the
    point). Touches aren't events, so a blast doesn't count as broker outbound in the
    contact rule: a reply to the blast is still the buyer reaching out."""
    first: dict[int, datetime] = {}
    for t in sorted(touches, key=lambda t: t.at):
        if t.campaign_id == campaign_id:
            first.setdefault(t.buyer_id, t.at)
    journeys = (journey(buyer_id, activities, since) for buyer_id, since in first.items())
    return funnel(journeys, (FunnelMetric.NDA_SIGNED, *LATER_STAGES))


def first_and_last(touches: Iterable[TouchAt]) -> dict[int, tuple[TouchAt, TouchAt]]:
    """Each buyer's earliest and latest touch on the deal, shown side by side (SPEC F1: no
    weighted model; the UI says attribution is indicative)."""
    seen: dict[int, tuple[TouchAt, TouchAt]] = {}
    for t in sorted(touches, key=lambda t: t.at):
        first, _ = seen.get(t.buyer_id, (t, t))
        seen[t.buyer_id] = (first, t)
    return seen
