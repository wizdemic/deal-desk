"""The seed world is plain data, so these tests need no database."""

from collections import Counter
from datetime import datetime

import pytest

from dealdesk.clock import SIM_START, week_of
from dealdesk.models.core import BusinessModel
from dealdesk.models.events import Channel, Direction, EventType, PassReason
from dealdesk.models.simulation import TimelineKind
from dealdesk.seed import catalog
from dealdesk.seed.world import FULL, LISTING_V1, SMALL, Storyline, World, build_world

EVENT_KEYS = {
    "broker_key", "deal_key", "buyer_key", "type", "channel", "direction",
    "occurred_at", "details", "note", "pass_reason",
}  # fmt: skip


@pytest.fixture(scope="module")
def world() -> World:
    return build_world(seed=42)


def events(world: World) -> list[dict]:
    return [i.payload for i in world.script if i.kind is TimelineKind.EVENT]


def occurred(payload: dict) -> datetime:
    return datetime.fromisoformat(payload["occurred_at"])


def test_same_seed_same_world():
    a, b = build_world(seed=7, size=SMALL), build_world(seed=7, size=SMALL)
    assert a.deals == b.deals
    assert a.buyers == b.buyers
    assert a.script == b.script


def test_different_seed_different_world():
    assert build_world(seed=1, size=SMALL).script != build_world(seed=2, size=SMALL).script


@pytest.mark.parametrize("size", [FULL, SMALL])
def test_sizes(size):
    w = build_world(size=size)
    assert len(w.buyers) == size.buyers
    assert [len(w.deals_of(b)) for b in w.brokers] == list(size.deals_per_broker)
    assert w.you.name == "Nigel"


@pytest.mark.parametrize("size", [FULL, SMALL])
def test_business_models_are_spread_evenly(size):
    w = build_world(size=size)
    assert set(Counter(d.business_model for d in w.deals_of(w.you))) == set(BusinessModel)
    for broker in w.brokers:
        counts = Counter(d.business_model for d in w.deals_of(broker))
        assert len(counts) == min(4, len(w.deals_of(broker)))
        assert max(counts.values()) - min(counts.values()) <= 1


def test_deal_keys_and_names_are_unique(world):
    assert len({d.key for d in world.deals}) == len(world.deals)
    assert len({d.name for d in world.deals}) == len(world.deals)


@pytest.mark.parametrize("size", [FULL, SMALL])
def test_no_deal_runs_out_of_buyers(size):
    w = build_world(size=size)
    signers = Counter(deal for _, deal in w.signed)
    assert max(signers.values()) < size.buyers  # someone is always left to sign


def test_deal_numbers_are_plausible(world):
    for d in world.deals:
        assert 100_000 <= d.asking_price <= 500_000
        assert 0 < d.ttm_profit < d.ttm_revenue
        assert 2.5 <= d.asking_price / d.ttm_profit <= 4.6  # rounding moves it slightly


def test_script_is_sorted_and_ends_before_the_simulation_does(world):
    times = [i.release_at for i in world.script]
    assert times == sorted(times)
    assert times[-1] < world.end


def test_events_never_arrive_before_they_happen(world):
    for item in world.script:
        if item.kind is TimelineKind.EVENT:
            assert occurred(item.payload) <= item.release_at


def test_history_exists_before_week_one(world):
    assert any(occurred(e) < SIM_START for e in events(world))


def test_event_payloads_use_valid_values(world):
    for e in events(world):
        assert set(e) <= EVENT_KEYS
        EventType(e["type"])
        Channel(e["channel"])
        Direction(e["direction"])
        assert (e["type"] == "pass") == ("pass_reason" in e)
        if "pass_reason" in e:
            assert PassReason(e["pass_reason"]) is not PassReason.OTHER


def test_every_key_points_at_something(world):
    brokers = {b.key for b in world.brokers}
    buyers = {b.key for b in world.buyers}
    deals = {d.key: d for d in world.deals}
    for item in world.script:
        p = item.payload
        deal = deals[p["deal_key"]]
        if item.kind is TimelineKind.EVENT:
            assert p["broker_key"] in brokers
            assert p["buyer_key"] in buyers
            assert p["broker_key"] == deal.owner_key  # ordinary activity is the owner's
        elif item.kind is TimelineKind.CHECKLIST_UPDATE:
            keys = {k for k, _ in catalog.CHECKLISTS[deal.business_model]}
            assert p["key"] in keys


def test_each_buyer_signs_each_nda_once(world):
    ndas = Counter(
        (e["buyer_key"], e["deal_key"]) for e in events(world) if e["type"] == "nda_signed"
    )
    assert ndas and max(ndas.values()) == 1
    assert set(ndas) <= world.signed


def test_conversations_follow_an_nda(world):
    signed_at = {
        (e["buyer_key"], e["deal_key"]): occurred(e)
        for e in events(world)
        if e["type"] == "nda_signed"
    }
    for e in events(world):
        if e["type"] != "nda_signed":
            assert signed_at[e["buyer_key"], e["deal_key"]] < occurred(e)


def test_activity_has_every_stage(world):
    types = Counter(e["type"] for e in events(world))
    for t in (
        "nda_signed",
        "diligence_question",
        "call_requested",
        "message",
        "call",
        "offer",
        "pass",
    ):
        assert types[t] > 0, t


def test_every_deal_starts_with_listing_copy_v1(world):
    v1 = [i for i in world.script if i.kind is TimelineKind.CAMPAIGN_START]
    assert sorted(i.payload["deal_key"] for i in v1) == sorted(d.key for d in world.deals)
    for item in v1:
        assert item.release_at < SIM_START
        assert item.payload["name"] == LISTING_V1
        assert item.payload["copy"]["headline"].endswith(" for sale")


class Quiet(Storyline):
    """Quietens one deal in weeks 3-4, leaves one to the script, and withholds one P&L."""

    name = "quiet"

    def prepare(self, world, rng):
        world.deals[0].quiet_weeks = {3, 4}
        world.deals[1].scripted_only = True
        world.deals[2].withheld_items = {catalog.PNL[0]}

    def script(self, world, rng):
        world.add_event(SIM_START, self.name, broker_key="broker-1", type="note")


def test_storylines_can_change_deals_and_add_items():
    w = build_world(size=SMALL, storylines=[Quiet()])
    quiet, scripted = w.deals[0].key, w.deals[1].key
    ndas = [e for e in events(w) if e["type"] == "nda_signed"]
    assert not any(e["deal_key"] == quiet and week_of(occurred(e)) in (3, 4) for e in ndas)
    assert not any(i.payload.get("deal_key") == scripted for i in w.script
                   if i.kind is TimelineKind.EVENT)  # fmt: skip
    assert [i.storyline for i in w.script].count("quiet") == 1
    pnl = [
        i.payload["status"]
        for i in w.script
        if i.kind is TimelineKind.CHECKLIST_UPDATE
        and i.payload["deal_key"] == w.deals[2].key
        and i.payload["key"] == catalog.PNL[0]
    ]
    assert pnl == ["requested"]  # requested, never received
