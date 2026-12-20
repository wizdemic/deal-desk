"""Each storyline must produce the exact situation its feature or rule needs."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from math import sqrt

import pytest

from dealdesk.clock import SIM_START, week_of, week_start
from dealdesk.models.events import Channel, Direction, EventType, PassReason
from dealdesk.models.simulation import TimelineKind
from dealdesk.seed import catalog
from dealdesk.seed.storylines import (
    ROLES,
    UNANSWERED_PER_WEEK,
    cast,
    default_storylines,
)
from dealdesk.seed.world import LISTING_V1, SMALL, World, build_world

BUYER_STARTS = ("diligence_question", "call_requested")  # a buyer-initiated contact


@pytest.fixture(scope="module")
def world() -> World:
    return build_world(seed=42, storylines=default_storylines())


@pytest.fixture(scope="module")
def roles(world):
    return cast(world)


def events(world: World, deal_key: str | None = None) -> list[dict]:
    return [
        i.payload
        for i in world.script
        if i.kind is TimelineKind.EVENT and deal_key in (None, i.payload.get("deal_key"))
    ]


def items(world: World, kind: TimelineKind, deal_key: str) -> list:
    return [i for i in world.script if i.kind is kind and i.payload["deal_key"] == deal_key]


def occurred(payload: dict) -> datetime:
    return datetime.fromisoformat(payload["occurred_at"])


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n."""
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def within_21_days(times: list[datetime]) -> bool:
    times = sorted(times)
    return any(times[i + 2] - times[i] <= timedelta(days=21) for i in range(len(times) - 2))


# --- the whole script stays loadable ---------------------------------------------------------


def test_every_role_is_cast_on_a_different_deal_of_yours(world, roles):
    assert set(roles) == {role for role, _ in ROLES}
    assert len({d.key for d in roles.values()}) == len(roles)
    assert all(d.owner_key == world.you.key for d in roles.values())


def test_script_rules_still_hold(world):
    brokers = {b.key for b in world.brokers}
    buyers = {b.key for b in world.buyers}
    deals = {d.key for d in world.deals}
    times = [i.release_at for i in world.script]
    assert times == sorted(times) and times[-1] < world.end
    for item in world.script:
        p = item.payload
        assert p["deal_key"] in deals
        if item.kind is TimelineKind.EVENT:
            assert occurred(p) <= item.release_at
            assert p["broker_key"] in brokers
            assert p.get("buyer_key", next(iter(buyers))) in buyers
            EventType(p["type"])
            for field, enum in (("channel", Channel), ("direction", Direction)):
                if field in p:
                    enum(p[field])
            assert (p["type"] == "pass") == ("pass_reason" in p)
        elif item.kind is TimelineKind.CAMPAIGN_START:
            assert p["created_by_broker_key"] in brokers
            assert set(p.get("recipient_buyer_keys", [])) <= buyers


def test_each_buyer_still_signs_each_nda_once(world):
    ndas = Counter(
        (e["buyer_key"], e["deal_key"]) for e in events(world) if e["type"] == "nda_signed"
    )
    assert max(ndas.values()) == 1


def test_same_seed_same_story():
    a = build_world(seed=5, size=SMALL, storylines=default_storylines())
    b = build_world(seed=5, size=SMALL, storylines=default_storylines())
    assert a.script == b.script


def test_small_world_casts_what_it_can():
    w = build_world(size=SMALL, storylines=default_storylines())
    assert set(cast(w)) == {"copy_lift", "copy_too_early", "email_blast", "unverified_financials"}
    assert any(i.storyline == "unanswered_buyers" for i in w.script)  # borrows shared deals


# --- F1 --------------------------------------------------------------------------------------


def test_copy_lift_is_a_clear_win(world, roles):
    deal = roles["copy_lift"]
    v2 = next(
        i
        for i in items(world, TimelineKind.CAMPAIGN_START, deal.key)
        if i.payload["name"] == "Listing v2"
    )
    signed = {
        e["buyer_key"]: occurred(e) for e in events(world, deal.key) if e["type"] == "nda_signed"
    }
    contacted = {e["buyer_key"] for e in events(world, deal.key) if e["type"] in BUYER_STARTS}
    funnel = {"v1": [0, 0], "v2": [0, 0]}  # [contacts, NDAs] per version
    for buyer, when in signed.items():
        version = funnel["v2" if when >= v2.release_at else "v1"]
        version[1] += 1
        version[0] += buyer in contacted
    (k1, n1), (k2, n2) = funnel["v1"], funnel["v2"]
    assert n1 >= 15 and n2 >= 15
    assert wilson(k1, n1)[1] < wilson(k2, n2)[0]  # intervals don't overlap


def test_copy_too_early_has_too_few_ndas(world, roles):
    deal = roles["copy_too_early"]
    v2 = next(
        i
        for i in items(world, TimelineKind.CAMPAIGN_START, deal.key)
        if i.payload["name"] == "Listing v2"
    )
    after = [
        e
        for e in events(world, deal.key)
        if e["type"] == "nda_signed" and occurred(e) >= v2.release_at
    ]
    assert 2 <= len(after) < 15


def test_email_blast_reaches_new_buyers_and_some_sign(world, roles):
    deal = roles["email_blast"]
    (blast,) = [
        i
        for i in items(world, TimelineKind.CAMPAIGN_START, deal.key)
        if i.payload["type"] == "email_blast"
    ]
    recipients = set(blast.payload["recipient_buyer_keys"])
    assert len(recipients) == 12 and blast.payload["one_off"]
    signed = {
        e["buyer_key"]: occurred(e) for e in events(world, deal.key) if e["type"] == "nda_signed"
    }
    assert all(signed[b] > blast.release_at for b in recipients if b in signed)
    assert len(recipients & set(signed)) >= 3


# --- F2 rules --------------------------------------------------------------------------------


def test_r3_pnl_is_requested_and_never_arrives(world, roles):
    deal = roles["unverified_financials"]
    pnl = [
        i.payload["status"]
        for i in items(world, TimelineKind.CHECKLIST_UPDATE, deal.key)
        if i.payload["key"] == catalog.PNL[0]
    ]
    assert pnl == ["requested"]


@pytest.mark.parametrize(
    ("role", "reason"),
    [
        ("unverified_financials", PassReason.FINANCIALS_UNVERIFIED),
        ("valuation_pushback", PassReason.VALUATION),
    ],
)
def test_r5_three_passes_for_one_reason_in_21_days(world, roles, role, reason):
    passes = [
        occurred(e) for e in events(world, roles[role].key) if e.get("pass_reason") == reason.value
    ]
    assert len(passes) >= 3 and within_21_days(passes)


def test_r7_deal_goes_quiet_for_14_days(world, roles):
    deal = roles["gone_quiet"]
    starts = [
        occurred(e) for e in events(world, deal.key) if e["type"] in ("nda_signed", *BUYER_STARTS)
    ]
    assert max(starts) <= world.end - timedelta(days=14)


def test_r1_unanswered_buyers_every_week(world):
    answered = {
        (e["buyer_key"], e["deal_key"])
        for e in events(world)
        if e.get("direction") == "outbound" and "buyer_key" in e
    }
    yours = {d.key for d in world.deals_of(world.you)}
    waiting = defaultdict(int)
    for e in events(world):
        key = (e.get("buyer_key"), e.get("deal_key"))
        if e["type"] in BUYER_STARTS and e["deal_key"] in yours and key not in answered:
            week = week_of(occurred(e))
            if week_start(week + 1) - occurred(e) > timedelta(hours=48):
                waiting[week] += 1
    assert all(waiting[w] >= UNANSWERED_PER_WEEK for w in range(1, world.weeks + 1))


def test_r1_an_open_broker_commitment(world):
    assert sum(e["type"] == "open_ask_on_broker" for e in events(world)) == 1


def test_r8_two_brokers_touch_one_buyer_in_one_week(world):
    touched = defaultdict(set)
    for e in events(world):
        if e.get("direction") == "outbound" and "buyer_key" in e:
            touched[e["buyer_key"], week_of(occurred(e))].add(e["broker_key"])
    assert any(len(brokers) >= 2 for brokers in touched.values())


# --- deal outcomes and late data -------------------------------------------------------------


def stages(world: World, deal_key: str) -> list[str]:
    return [i.payload["to_stage"] for i in items(world, TimelineKind.STAGE_CHANGE, deal_key)]


def test_deal_outcomes(world, roles):
    assert stages(world, roles["loi"].key) == ["loi", "dd"]
    assert stages(world, roles["loi_falls_through"].key) == ["loi", "live"]
    assert stages(world, roles["withdrawn"].key) == ["withdrawn"]
    moved = Counter(
        i.payload["to_stage"] for i in world.script if i.kind is TimelineKind.STAGE_CHANGE
    )
    assert moved == {"loi": 2, "dd": 1, "live": 1, "withdrawn": 1}


def test_lois_follow_an_offer(world, roles):
    for role in ("loi", "loi_falls_through"):
        deal = roles[role]
        (loi,) = [
            i
            for i in items(world, TimelineKind.STAGE_CHANGE, deal.key)
            if i.payload["to_stage"] == "loi"
        ]
        offers = [
            e for e in events(world, deal.key) if e["type"] == "offer" and e["details"].get("loi")
        ]
        assert offers and occurred(offers[0]) < loi.release_at


def test_withdrawn_deal_takes_its_listing_down(world, roles):
    deal = roles["withdrawn"]
    (end,) = items(world, TimelineKind.CAMPAIGN_END, deal.key)
    assert end.payload["name"] == LISTING_V1
    later = [
        e
        for e in events(world, deal.key)
        if e["type"] == "nda_signed" and occurred(e) > end.release_at
    ]
    assert not later


def test_some_events_arrive_in_a_later_week(world):
    late = [
        i
        for i in world.script
        if i.kind is TimelineKind.EVENT and week_of(occurred(i.payload)) < week_of(i.release_at)
    ]
    assert len(late) >= 2
    assert all(occurred(i.payload) >= SIM_START for i in late)
