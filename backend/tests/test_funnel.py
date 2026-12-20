"""The F1 funnel definitions, case by case, then on the seed's scripted storylines."""

from datetime import UTC, datetime, timedelta
from itertools import count

import pytest

from dealdesk.models.campaign import ExpectedDirection, FunnelMetric
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.models.simulation import TimelineKind
from dealdesk.seed.storylines import cast, default_storylines
from dealdesk.seed.world import World, build_world
from dealdesk.tracker.funnel import (
    FUNNEL_VERSION,
    Activity,
    Interval,
    SignedNda,
    TouchAt,
    Verdict,
    Version,
    assign_ndas,
    campaign_funnel,
    compare,
    copy_funnels,
    first_and_last,
    journey,
    wilson,
)

T0 = datetime(2027, 1, 4, 9, tzinfo=UTC)  # Monday of week 1
CONTACT = FunnelMetric.BUYER_INITIATED_CONTACT
IN, OUT = Direction.INBOUND, Direction.OUTBOUND


def days(n: float) -> timedelta:
    return timedelta(days=n)


def nda(buyer: int, at: datetime) -> Activity:
    return Activity(at, buyer, EventType.NDA_SIGNED, IN)


# --- Wilson interval ---------------------------------------------------------------------------


def test_funnel_version_is_set():
    assert FUNNEL_VERSION == 1


@pytest.mark.parametrize(
    # Reference values from solving the Wilson quadratic directly, not from this module.
    ("hits", "n", "low", "high"),
    [
        (3, 25, 0.0417, 0.2996),  # copy_lift before: 12%
        (15, 25, 0.4074, 0.7660),  # copy_lift after: 60%
        (0, 10, 0.0, 0.2775),  # no hits still gives an upper bound
        (10, 10, 0.7225, 1.0),
    ],
)
def test_wilson_matches_reference_values(hits, n, low, high):
    interval = wilson(hits, n)
    assert interval is not None
    assert interval.low == pytest.approx(low, abs=1e-4)
    assert interval.high == pytest.approx(high, abs=1e-4)


def test_wilson_has_no_interval_without_data():
    assert wilson(0, 0) is None


def test_intervals_that_touch_overlap():
    assert Interval(0.1, 0.3).overlaps(Interval(0.3, 0.5))
    assert not Interval(0.1, 0.29).overlaps(Interval(0.3, 0.5))


# --- one buyer's journey -----------------------------------------------------------------------


def test_journey_notes_each_stage_once_at_its_first_time():
    acts = [
        nda(1, T0),
        Activity(T0 + days(1), 1, EventType.DILIGENCE_QUESTION, IN),
        Activity(T0 + days(1.2), 1, EventType.MESSAGE, OUT),
        Activity(T0 + days(3), 1, EventType.CALL, OUT),
        Activity(T0 + days(5), 1, EventType.MEETING, OUT),
        Activity(T0 + days(9), 1, EventType.OFFER, IN),
    ]
    j = journey(1, acts, T0)
    assert j.reached == {
        FunnelMetric.NDA_SIGNED: T0,
        CONTACT: T0 + days(1),
        FunnelMetric.CALL_HELD: T0 + days(3),
        FunnelMetric.OFFER: T0 + days(9),
    }


def test_a_reply_within_7_days_of_broker_outbound_is_not_buyer_initiated():
    acts = [
        nda(1, T0),
        Activity(T0 + days(1), 1, EventType.MESSAGE, OUT),  # broker chases
        Activity(T0 + days(2), 1, EventType.MESSAGE, IN),  # buyer answers: a reply
    ]
    assert CONTACT not in journey(1, acts, T0).reached


def test_buyer_message_after_8_quiet_days_is_buyer_initiated():
    acts = [
        nda(1, T0),
        Activity(T0 + days(1), 1, EventType.MESSAGE, OUT),
        Activity(T0 + days(9), 1, EventType.DILIGENCE_QUESTION, IN),
    ]
    assert journey(1, acts, T0).reached[CONTACT] == T0 + days(9)


def test_broker_outbound_before_the_nda_still_counts_for_the_quiet_window():
    acts = [
        Activity(T0 - days(1), 1, EventType.MESSAGE, OUT),
        nda(1, T0),
        Activity(T0 + days(1), 1, EventType.MESSAGE, IN),
    ]
    assert CONTACT not in journey(1, acts, T0).reached


def test_activity_before_since_and_other_buyers_are_ignored():
    acts = [
        Activity(T0 - days(1), 1, EventType.CALL, OUT),
        Activity(T0 + days(1), 2, EventType.OFFER, IN),
        nda(1, T0),
    ]
    assert journey(1, acts, T0).reached == {FunnelMetric.NDA_SIGNED: T0}


def test_inbound_nda_and_call_request_types_are_judged_correctly():
    acts = [
        nda(1, T0),  # inbound, but an NDA is not a contact
        Activity(T0 + days(1), 1, EventType.CALL_REQUESTED, IN),  # a contact, not a call held
    ]
    reached = journey(1, acts, T0).reached
    assert reached[CONTACT] == T0 + days(1)
    assert FunnelMetric.CALL_HELD not in reached


def test_journey_keeps_the_first_pass_reason():
    acts = [
        nda(1, T0),
        Activity(T0 + days(2), 1, EventType.PASS, IN, PassReason.VALUATION),
        Activity(T0 + days(4), 1, EventType.PASS, IN, PassReason.TIMING),
    ]
    assert journey(1, acts, T0).pass_reason is PassReason.VALUATION


# --- copy versions ------------------------------------------------------------------------------


V1 = Version(campaign_id=10, started_at=T0 - days(14), ended_at=T0)
V2 = Version(campaign_id=11, started_at=T0, ended_at=None)


def test_ndas_split_by_the_version_live_at_signing_and_the_switch_moment_goes_to_new_copy():
    acts = [
        nda(1, T0 - days(3)),
        nda(2, T0),  # signed exactly at the switch
        nda(3, T0 + days(2)),
        Activity(T0 + days(1), 1, EventType.MESSAGE, IN),  # buyer 1's contact stays with v1
    ]
    result = copy_funnels([V2, V1], acts, now=T0 + days(7))  # order given doesn't matter
    v1, v2 = result.versions
    assert (v1.version, v1.funnel.n, v1.funnel.stages[CONTACT].count) == (V1, 1, 1)
    assert (v2.version, v2.funnel.n, v2.funnel.stages[CONTACT].count) == (V2, 2, 0)
    assert result.unattributed_ndas == 0


def test_assign_ndas_lists_first_ndas_oldest_first_with_their_version():
    acts = [nda(2, T0 + days(2)), nda(1, T0 - days(3)), nda(1, T0 + days(1)), nda(3, T0 - days(30))]
    assert assign_ndas([V1, V2], acts) == [
        SignedNda(3, T0 - days(30), None),  # before any copy version
        SignedNda(1, T0 - days(3), V1.campaign_id),  # buyer 1's second NDA is ignored
        SignedNda(2, T0 + days(2), V2.campaign_id),
    ]


def test_only_a_buyers_first_nda_counts():
    acts = [nda(1, T0 - days(3)), nda(1, T0 + days(1))]
    v1, v2 = copy_funnels([V1, V2], acts, now=T0 + days(7)).versions
    assert (v1.funnel.n, v2.funnel.n) == (1, 0)


def test_nda_before_any_version_is_unattributed():
    result = copy_funnels([V2], [nda(1, T0 - days(1))], now=T0 + days(7))
    assert result.unattributed_ndas == 1
    assert result.versions[0].funnel.n == 0


def test_live_version_runs_until_now_and_short_versions_are_flagged():
    short = Version(campaign_id=12, started_at=T0, ended_at=T0 + days(2))
    live = Version(campaign_id=13, started_at=T0 + days(2), ended_at=None)
    acts = [nda(1, T0 + days(3)), nda(2, T0 + days(4))]
    first, second = copy_funnels([short, live], acts, now=T0 + days(16)).versions
    assert first.too_short and first.live_for == days(2)
    assert not second.too_short and second.live_for == days(14)
    assert second.ndas_per_week == pytest.approx(1.0)


def test_an_empty_version_has_no_rates():
    (only,) = copy_funnels([V2], [], now=T0 + days(7)).versions
    assert only.funnel.n == 0
    assert only.funnel.stages[CONTACT].rate is None
    assert only.funnel.stages[CONTACT].interval is None


# --- verdicts -----------------------------------------------------------------------------------


def versions_with(before: tuple[int, int], after: tuple[int, int], run: float = 14):
    """Two versions with (contacts, NDAs) each, live for `run` days apiece."""
    old = Version(1, T0, T0 + days(run))
    new = Version(2, T0 + days(run), None)
    buyer = count(1)
    acts: list[Activity] = []
    for version, (contacts, ndas) in ((old, before), (new, after)):
        for i in range(ndas):
            b = next(buyer)
            acts.append(nda(b, version.started_at + timedelta(hours=1)))
            if i < contacts:
                acts.append(
                    Activity(version.started_at + timedelta(hours=5), b, EventType.MESSAGE, IN)
                )
    return copy_funnels([old, new], acts, now=T0 + days(2 * run)).versions


def test_clear_lift_matching_the_hypothesis():
    before, after = versions_with((3, 25), (15, 25))
    c = compare(before, after, CONTACT, ExpectedDirection.INCREASE)
    assert (c.verdict, c.as_expected) == (Verdict.CLEARLY_HIGHER, True)


def test_clear_drop_against_the_hypothesis():
    before, after = versions_with((15, 25), (3, 25))
    c = compare(before, after, CONTACT, ExpectedDirection.INCREASE)
    assert (c.verdict, c.as_expected) == (Verdict.CLEARLY_LOWER, False)


def test_clear_drop_when_a_drop_was_expected():
    before, after = versions_with((15, 25), (3, 25))
    c = compare(before, after, CONTACT, ExpectedDirection.DECREASE)
    assert c.as_expected is True


def test_overlapping_intervals_are_not_enough_evidence():
    before, after = versions_with((5, 25), (8, 25))
    c = compare(before, after, CONTACT, ExpectedDirection.INCREASE)
    assert (c.verdict, c.as_expected) == (Verdict.NOT_ENOUGH_EVIDENCE, None)


def test_fewer_than_15_ndas_is_not_enough_evidence_even_with_a_big_gap():
    before, after = versions_with((0, 14), (14, 14))
    assert compare(before, after, CONTACT, ExpectedDirection.INCREASE).verdict is (
        Verdict.NOT_ENOUGH_EVIDENCE
    )


def test_a_version_under_3_days_is_too_short_whatever_the_numbers():
    before, after = versions_with((3, 25), (15, 25), run=2)
    assert compare(before, after, CONTACT, ExpectedDirection.INCREASE).verdict is Verdict.TOO_SHORT


def test_nda_hypotheses_get_no_interval_verdict():
    before, after = versions_with((3, 25), (15, 25))
    c = compare(before, after, FunnelMetric.NDA_SIGNED, ExpectedDirection.INCREASE)
    assert c.verdict is Verdict.NOT_A_RATE


# --- campaigns and attribution ------------------------------------------------------------------


def test_campaign_funnel_counts_from_each_buyers_first_touch():
    touches = [TouchAt(5, 1, T0), TouchAt(5, 2, T0), TouchAt(5, 1, T0 + days(2)), TouchAt(6, 3, T0)]
    acts = [
        nda(9, T0 - days(1)),  # not touched by campaign 5
        nda(1, T0 + days(1)),
        Activity(T0 + days(1.5), 1, EventType.MESSAGE, IN),  # replying to the blast counts
        nda(2, T0 - days(1)),  # signed before the touch: not credited to the campaign
    ]
    f = campaign_funnel(5, touches, acts)
    assert f.n == 2
    assert f.stages[FunnelMetric.NDA_SIGNED].count == 1
    assert f.stages[CONTACT].count == 1


def test_first_and_last_touch_per_buyer():
    a, b, c = TouchAt(1, 7, T0), TouchAt(2, 7, T0 + days(3)), TouchAt(3, 7, T0 + days(1))
    lone = TouchAt(1, 8, T0)
    assert first_and_last([b, lone, a, c]) == {7: (a, b), 8: (lone, lone)}


# --- the seed's storylines ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def world() -> World:
    return build_world(seed=42, storylines=default_storylines())


def _deal_activity(world: World, deal_key: str) -> list[Activity]:
    ids = {b.key: i for i, b in enumerate(world.buyers)}
    return [
        Activity(
            datetime.fromisoformat(p["occurred_at"]),
            ids[p["buyer_key"]],
            EventType(p["type"]),
            Direction(p["direction"]) if p.get("direction") else None,
            PassReason(p["pass_reason"]) if p.get("pass_reason") else None,
        )
        for i in world.script
        if i.kind is TimelineKind.EVENT
        and (p := i.payload).get("deal_key") == deal_key
        and p.get("buyer_key")
    ]


def _copy_versions(world: World, deal_key: str) -> list[Version]:
    """Copy versions as the simulation creates them: each new one ends the last."""
    starts = [
        i.release_at
        for i in world.script
        if i.kind is TimelineKind.CAMPAIGN_START
        and i.payload["deal_key"] == deal_key
        and i.payload["type"] == "listing_copy"
    ]
    ends = [*starts[1:], None]
    return [Version(n, s, e) for n, (s, e) in enumerate(zip(starts, ends, strict=True))]


def test_seed_copy_lift_names_a_winner(world):
    deal = cast(world)["copy_lift"]
    v1, v2 = copy_funnels(
        _copy_versions(world, deal.key), _deal_activity(world, deal.key), world.end
    ).versions
    assert (v1.funnel.n, v1.funnel.stages[CONTACT].count) == (25, 3)
    assert (v2.funnel.n, v2.funnel.stages[CONTACT].count) == (25, 15)
    c = compare(v1, v2, CONTACT, ExpectedDirection.INCREASE)
    assert (c.verdict, c.as_expected) == (Verdict.CLEARLY_HIGHER, True)


def test_seed_copy_too_early_is_not_enough_evidence(world):
    deal = cast(world)["copy_too_early"]
    result = copy_funnels(
        _copy_versions(world, deal.key), _deal_activity(world, deal.key), world.end
    )
    v1, v2 = result.versions
    assert 2 <= v2.funnel.n < 15
    assert result.unattributed_ndas == 0
    assert compare(v1, v2, CONTACT, ExpectedDirection.INCREASE).verdict is (
        Verdict.NOT_ENOUGH_EVIDENCE
    )


def test_seed_email_blast_funnel(world):
    deal = cast(world)["email_blast"]
    ids = {b.key: i for i, b in enumerate(world.buyers)}
    (blast,) = [
        i
        for i in world.script
        if i.kind is TimelineKind.CAMPAIGN_START and i.payload["type"] == "email_blast"
    ]
    touches = [TouchAt(1, ids[k], blast.release_at) for k in blast.payload["recipient_buyer_keys"]]
    f = campaign_funnel(1, touches, _deal_activity(world, deal.key))
    assert f.n == 12
    assert f.stages[FunnelMetric.NDA_SIGNED].count == 3
    assert f.stages[CONTACT].count == 1
