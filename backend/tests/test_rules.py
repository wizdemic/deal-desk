"""Next-step rules v1, case by case, then on the seed's storylines across many seeds."""

from datetime import UTC, datetime, timedelta
from itertools import count

import pytest

from dealdesk.models.core import DealStage
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.models.next_steps import RuleId
from dealdesk.rules.v1 import (
    RULES_VERSION,
    DealState,
    Evidence,
    OpenBlocker,
    RequestedItem,
    RuleEvent,
    SentTouch,
    Snapshot,
    Wanter,
    evaluate,
    r1_buyer_waiting,
    r3_seller_overdue,
    r5_repeated_pass_reason,
    r7_gone_quiet,
    r8_touched_too_often,
)
from dealdesk.seed.storylines import cast, default_storylines
from dealdesk.seed.world import build_world
from tests.seed_snapshot import end_of_week, snapshot_at

NOW = datetime(2027, 2, 1, tzinfo=UTC)  # start of week 5
IN, OUT = Direction.INBOUND, Direction.OUTBOUND
LIVE = DealState(1, DealStage.LIVE, NOW - timedelta(days=60))
_ids = count(1)


def hours(n: float) -> timedelta:
    return timedelta(hours=n)


def days(n: float) -> timedelta:
    return timedelta(days=n)


def ev(ago: timedelta, type_: EventType, direction=None, *, buyer=7, deal=1, broker=1, **fields):
    return RuleEvent(next(_ids), NOW - ago, deal, buyer, broker, type_, direction, **fields)


def snap(*events, deals=(LIVE,), **rest) -> Snapshot:
    return Snapshot(now=NOW, deals=list(deals), events=list(events), **rest)


def test_rules_version():
    assert RULES_VERSION == "rules.v1"


# --- R1 -------------------------------------------------------------------------------------------


def test_r1_question_unanswered_for_more_than_48_hours():
    q = ev(hours(49), EventType.DILIGENCE_QUESTION, IN, note="What's the margin?", topic="margin")
    (t,) = r1_buyer_waiting(snap(q))
    assert (t.rule_id, t.deal_id, t.buyer_id) == (RuleId.R1, 1, 7)
    assert t.evidence == (Evidence("event", q.id),)
    assert (t.params["waiting_for"], t.params["asked"]) == ("reply", "diligence_question")
    assert (t.params["hours"], t.params["note"], t.params["topic"]) == (
        49,
        "What's the margin?",
        "margin",
    )


def test_r1_waits_48_hours_before_firing():
    assert r1_buyer_waiting(snap(ev(hours(48), EventType.MESSAGE, IN))) == []


@pytest.mark.parametrize(
    "answer",
    [
        (EventType.MESSAGE, OUT),
        (EventType.CALL, IN),  # the buyer rang; talking answers it either way
        (EventType.MEETING, None),
        (EventType.PASS, IN),  # the buyer left: no one is waiting
    ],
)
def test_r1_answered_or_ended(answer):
    q = ev(hours(60), EventType.CALL_REQUESTED, IN)
    assert r1_buyer_waiting(snap(q, ev(hours(50), *answer))) == []


def test_r1_waiting_starts_at_the_first_unanswered_message_and_lists_all():
    old = ev(days(5), EventType.MESSAGE, IN)
    reply = ev(days(4), EventType.MESSAGE, OUT)
    first = ev(days(3), EventType.DILIGENCE_QUESTION, IN)
    second = ev(days(1), EventType.MESSAGE, IN)
    (t,) = r1_buyer_waiting(snap(old, reply, first, second))
    assert t.evidence == (Evidence("event", first.id), Evidence("event", second.id))
    assert t.params["hours"] == 72


def test_r1_promise_logged_with_its_reply_stays_open_until_something_later():
    q = ev(days(4), EventType.DILIGENCE_QUESTION, IN)
    reply = ev(days(3), EventType.MESSAGE, OUT, note="I'll send the P&L tomorrow")
    promise = RuleEvent(
        next(_ids), reply.at, 1, 7, 1, EventType.OPEN_ASK_ON_BROKER, OUT, note="P&L"
    )
    (t,) = r1_buyer_waiting(snap(q, reply, promise))
    assert (t.params["waiting_for"], t.params["asked"]) == ("promise", "open_ask_on_broker")
    assert t.evidence == (Evidence("event", promise.id),)
    delivered = ev(days(1), EventType.MESSAGE, OUT)
    assert r1_buyer_waiting(snap(q, reply, promise, delivered)) == []


def test_r1_ignores_other_pairs_notes_and_inactive_deals():
    closed = DealState(2, DealStage.WITHDRAWN, None)
    s = snap(
        ev(days(3), EventType.MESSAGE, IN, deal=2),  # deal withdrawn
        ev(days(3), EventType.NOTE, None),  # a note isn't a message
        ev(days(3), EventType.NDA_SIGNED, IN),  # nor is an NDA
        ev(days(3), EventType.MESSAGE, IN, buyer=None),  # no buyer
        deals=(LIVE, closed),
    )
    assert r1_buyer_waiting(s) == []


def test_r1_a_reply_on_another_deal_does_not_count():
    q = ev(days(3), EventType.MESSAGE, IN, deal=1)
    other = DealState(2, DealStage.LIVE, None)
    (t,) = r1_buyer_waiting(
        snap(q, ev(days(2), EventType.MESSAGE, OUT, deal=2), deals=(LIVE, other))
    )
    assert t.deal_id == 1


# --- R3 -------------------------------------------------------------------------------------------


def test_r3_lists_overdue_items_and_blockers_per_deal_oldest_first():
    ava, ben = Wanter(7, "Ava Lindqvist"), Wanter(8, "Ben Hartlow")
    newer = RequestedItem(11, 1, "Inventory report", NOW - days(6))
    older = RequestedItem(12, 1, "P&L (24 months)", NOW - days(9), wanted_by=(ava, ben))
    recent = RequestedItem(13, 1, "Supplier list", NOW - days(5))  # exactly 5 days: not yet
    blocker = OpenBlocker(21, 1, "No 2024 P&L", NOW - days(8), wanted_by=(ben,))
    (t,) = r3_seller_overdue(snap(requested_items=[newer, older, recent], open_blockers=[blocker]))
    assert (t.rule_id, t.deal_id, t.buyer_id) == (RuleId.R3, 1, None)
    assert t.evidence == (
        Evidence("checklist_item", 12),
        Evidence("checklist_item", 11),
        Evidence("seller_blocker", 21),
    )
    assert t.params == {
        "items": [
            {"label": "P&L (24 months)", "days": 9, "buyers": ["Ava Lindqvist", "Ben Hartlow"]},
            {"label": "Inventory report", "days": 6, "buyers": []},
        ],
        "blockers": [{"description": "No 2024 P&L", "days": 8, "buyers": ["Ben Hartlow"]}],
    }


def test_r3_blocker_alone_and_inactive_deals():
    closed = DealState(2, DealStage.CLOSED_WON, None)
    s = snap(
        open_blockers=[OpenBlocker(1, 1, "Seller away", NOW - days(6))],
        requested_items=[RequestedItem(2, 2, "P&L", NOW - days(30))],
        deals=(LIVE, closed),
    )
    (t,) = r3_seller_overdue(s)
    assert (t.deal_id, t.params["items"]) == (1, [])


# --- R5 -------------------------------------------------------------------------------------------


def passes(reason, *ages, deal=1):
    return [
        ev(age, EventType.PASS, IN, buyer=100 + i, deal=deal, pass_reason=reason)
        for i, age in enumerate(ages)
    ]


def test_r5_three_same_reason_passes_within_21_days():
    found = passes(PassReason.VALUATION, days(20), days(10), days(1))
    (t,) = r5_repeated_pass_reason(snap(*found, *passes(PassReason.TIMING, days(2), days(3))))
    assert t.params == {"reasons": [{"reason": "valuation", "count": 3}]}
    assert t.evidence == tuple(Evidence("event", e.id) for e in found)


def test_r5_window_is_21_days_and_other_is_no_theme():
    s = snap(
        *passes(PassReason.VALUATION, days(22), days(10), days(1)),
        *passes(PassReason.OTHER, days(1), days(2), days(3)),
    )
    assert r5_repeated_pass_reason(s) == []


def test_r5_names_every_repeated_reason_most_common_first():
    s = snap(
        *passes(PassReason.TIMING, days(1), days(2), days(3)),
        *passes(PassReason.VALUATION, days(4), days(5), days(6), days(7)),
    )
    (t,) = r5_repeated_pass_reason(s)
    assert [r["reason"] for r in t.params["reasons"]] == ["valuation", "timing"]


# --- R7 -------------------------------------------------------------------------------------------


def test_r7_fires_after_14_quiet_days():
    last = ev(days(14), EventType.NDA_SIGNED, IN)
    (t,) = r7_gone_quiet(snap(last))
    assert (t.rule_id, t.buyer_id, t.params["quiet_days"]) == (RuleId.R7, None, 14)
    assert t.evidence == (Evidence("event", last.id),)


def test_r7_any_nda_or_buyer_initiated_contact_in_14_days_keeps_it_quiet():
    assert r7_gone_quiet(snap(ev(days(13), EventType.NDA_SIGNED, IN))) == []
    assert r7_gone_quiet(snap(ev(days(13), EventType.CALL_REQUESTED, IN))) == []


def test_r7_a_reply_to_the_broker_is_not_buyer_initiated():
    s = snap(
        ev(days(20), EventType.NDA_SIGNED, IN),
        ev(days(6), EventType.MESSAGE, OUT),  # broker chases
        ev(days(5), EventType.MESSAGE, IN),  # buyer replies: not a sign of interest in the copy
    )
    (t,) = r7_gone_quiet(s)
    assert t.params["quiet_days"] == 20


def test_r7_only_live_deals_live_for_14_days():
    fresh = DealState(1, DealStage.LIVE, NOW - days(13))  # back from a failed LOI 13 days ago
    loi = DealState(2, DealStage.LOI, NOW - days(60))
    never = DealState(3, DealStage.LIVE, None)
    assert r7_gone_quiet(snap(deals=(fresh, loi, never))) == []
    quiet = DealState(1, DealStage.LIVE, NOW - days(15))
    (t,) = r7_gone_quiet(snap(deals=(quiet,)))
    assert (t.evidence, t.params) == ((), {"quiet_days": 15, "last_signal": None})


# --- R8 -------------------------------------------------------------------------------------------


OTHER_DEAL = DealState(2, DealStage.LIVE, NOW - days(60))


def test_r8_two_unprompted_pitches_in_7_days_warn_on_each_deal():
    mine = ev(days(2), EventType.MESSAGE, OUT, deal=1, broker=1)
    theirs = ev(days(5), EventType.MESSAGE, OUT, deal=2, broker=2)
    triggers = r8_touched_too_often(snap(mine, theirs, deals=(LIVE, OTHER_DEAL)))
    assert [(t.deal_id, t.buyer_id) for t in triggers] == [(1, 7), (2, 7)]
    assert triggers[0].evidence == (Evidence("event", theirs.id), Evidence("event", mine.id))
    assert triggers[0].params == {"touches": 2, "deal_ids": [1, 2]}


def test_r8_campaign_sends_count_as_touches():
    blast = SentTouch(5, NOW - days(3), 2, 7)
    pitch = ev(days(1), EventType.MESSAGE, OUT, deal=1)
    triggers = r8_touched_too_often(snap(pitch, sent_touches=[blast], deals=(LIVE, OTHER_DEAL)))
    assert triggers[0].evidence == (Evidence("touch", 5), Evidence("event", pitch.id))


def test_r8_replies_to_an_asking_buyer_and_old_pitches_do_not_count():
    s = snap(
        ev(days(3), EventType.DILIGENCE_QUESTION, IN),
        ev(days(2.9), EventType.MESSAGE, OUT),  # a reply
        ev(days(2), EventType.MESSAGE, OUT),  # still within 7 days of the question
        ev(days(8), EventType.MESSAGE, OUT, deal=2),  # more than 7 days ago
        deals=(LIVE, OTHER_DEAL),
    )
    assert r8_touched_too_often(s) == []


def test_r8_skips_inactive_deals_but_still_counts_their_touches():
    gone = DealState(2, DealStage.WITHDRAWN, None)
    s = snap(
        ev(days(1), EventType.MESSAGE, OUT, deal=1),
        ev(days(2), EventType.MESSAGE, OUT, deal=2),
        deals=(LIVE, gone),
    )
    (t,) = r8_touched_too_often(s)
    assert (t.deal_id, t.params["touches"]) == (1, 2)


def test_evaluate_runs_every_rule_in_order():
    s = snap(
        ev(days(3), EventType.MESSAGE, IN),
        requested_items=[RequestedItem(1, 1, "P&L", NOW - days(9))],
    )
    assert [t.rule_id for t in evaluate(s)] == [RuleId.R1, RuleId.R3]


# --- the seed's storylines, across seeds --------------------------------------------------------

SEEDS = range(12)


@pytest.fixture(scope="module", params=SEEDS)
def weeks(request):
    """For one seed: the storyline cast and every week's triggers."""
    world = build_world(seed=request.param, storylines=default_storylines())
    index = {d.key: i for i, d in enumerate(world.deals)}
    roles = {role: index[deal.key] for role, deal in cast(world).items()}
    triggers = {w: evaluate(snapshot_at(world, end_of_week(w))) for w in range(1, 9)}
    return roles, triggers


def fired(triggers, rule, deal_id):
    return [t for t in triggers if t.rule_id is rule and t.deal_id == deal_id]


def test_seed_r1_promise_is_open_after_week_2(weeks):
    _, triggers = weeks
    assert any(t.params["waiting_for"] == "promise" for t in triggers[2] if t.rule_id is RuleId.R1)


def test_seed_r1_unanswered_buyers_pile_up_two_a_week(weeks):
    _, triggers = weeks
    counts = [sum(t.rule_id is RuleId.R1 for t in triggers[w]) for w in range(1, 9)]
    assert counts[0] >= 2 and all(b >= a + 2 for a, b in zip(counts, counts[1:], strict=False))


def test_seed_r3_chases_the_withheld_pnl_every_week(weeks):
    roles, triggers = weeks
    for w in range(1, 9):
        (t,) = fired(triggers[w], RuleId.R3, roles["unverified_financials"])
        assert any("P&L" in item["label"] for item in t.params["items"])


def test_seed_r5_themes(weeks):
    roles, triggers = weeks
    (fin,) = fired(triggers[6], RuleId.R5, roles["unverified_financials"])
    assert "financials_unverified" in [r["reason"] for r in fin.params["reasons"]]
    (val,) = fired(triggers[4], RuleId.R5, roles["valuation_pushback"])
    assert "valuation" in [r["reason"] for r in val.params["reasons"]]


def test_seed_r7_gone_quiet_is_flagged_in_weeks_7_and_8(weeks):
    roles, triggers = weeks
    assert all(fired(triggers[w], RuleId.R7, roles["gone_quiet"]) for w in (7, 8))
    assert not any(fired(triggers[w], RuleId.R7, roles["loi"]) for w in range(4, 9))


def test_seed_r8_only_the_week_3_collision(weeks):
    """One buyer, pitched by two brokers on two deals in week 3; if they were also in that
    week's email blast, they're warned on that deal too. No one else, in no other week."""
    _, triggers = weeks
    warned = {w: [t for t in triggers[w] if t.rule_id is RuleId.R8] for w in range(1, 9)}
    assert len({t.buyer_id for t in warned[3]}) == 1
    assert len(warned[3]) >= 2
    assert all(warned[w] == [] for w in (1, 2, 4, 5, 6, 7, 8))


def test_seed_withdrawn_deal_gets_nothing_once_withdrawn(weeks):
    roles, triggers = weeks
    assert not any(t.deal_id == roles["withdrawn"] for w in range(4, 9) for t in triggers[w])
