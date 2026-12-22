"""The evaluation harness: how proposals are scored, the report, and the precision bar (SPEC §9)."""

from datetime import UTC, datetime

import pytest

from dealdesk.extract.evaluate import PRECISION_BAR, Tally, evaluate, render, score
from dealdesk.extract.golden import GOLDEN, Expected, Scenario, load_set
from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules import RuleExtractor

SENT = datetime(2027, 1, 11, 9, 0, tzinfo=UTC)
Q = ItemKind.DILIGENCE_QUESTION


def scenario(*expected: Expected, channel: str = "chat") -> Scenario:
    messages = [InputMessage(f"line {n}", "buyer", SENT, "text") for n in (1, 2)]
    return Scenario("s", "S", channel, messages, DealContext(), list(expected), {})


def proposal(line: int, kind: ItemKind = Q, review: bool = False, **payload) -> ProposedItem:
    return ProposedItem(
        kind=kind,
        payload=payload,
        matched_text="text",
        line_ref=f"line {line}",
        extractor="test",
        needs_review=review,
    )


def statuses(outcomes) -> list[tuple[str, str, bool]]:
    return [(o.line_ref, o.status, o.wrong_field) for o in outcomes]


def test_a_matching_proposal_is_a_hit():
    outcomes = score(
        scenario(Expected("line 1", Q, {"topic": "churn"})), [proposal(1, topic="churn")]
    )
    assert statuses(outcomes) == [("line 1", "hit", False)]


def test_fields_not_listed_are_not_scored():
    outcomes = score(scenario(Expected("line 1", Q, {})), [proposal(1, topic="anything")])
    assert statuses(outcomes) == [("line 1", "hit", False)]


def test_a_wrong_field_is_a_false_positive_and_a_miss():
    outcomes = score(
        scenario(Expected("line 1", Q, {"topic": "churn"})), [proposal(1, topic="seo")]
    )
    assert statuses(outcomes) == [("line 1", "false_positive", True), ("line 1", "miss", True)]


def test_the_wrong_message_or_kind_is_no_hit():
    expected = Expected("line 1", Q, {})
    outcomes = score(scenario(expected), [proposal(2), proposal(1, kind=ItemKind.PASS)])
    assert statuses(outcomes) == [
        ("line 2", "false_positive", False),
        ("line 1", "false_positive", False),
        ("line 1", "miss", False),
    ]


def test_pairing_is_one_to_one():
    two = scenario(Expected("line 1", Q, {}), Expected("line 1", Q, {}))
    assert [o.status for o in score(two, [proposal(1)])] == ["hit", "miss"]
    one = scenario(Expected("line 1", Q, {}))
    assert [o.status for o in score(one, [proposal(1), proposal(1)])] == ["hit", "false_positive"]


def test_amounts_compare_as_numbers():
    expected = Expected("line 1", ItemKind.OFFER, {"amount": 450000})
    outcomes = score(scenario(expected), [proposal(1, ItemKind.OFFER, amount=450000.0)])
    assert [o.status for o in outcomes] == ["hit"]


def test_tally_counts_review_and_leaves_empty_ratios_undefined():
    tally = Tally()
    assert (tally.precision, tally.recall, tally.f1) == (None, None, None)
    for o in score(
        scenario(Expected("line 1", Q, {}), Expected("line 2", Q, {})),
        [proposal(1, review=True), proposal(1, kind=ItemKind.PASS)],
    ):
        tally.add(o)
    assert (tally.hits, tally.false_positives, tally.misses, tally.to_review) == (1, 1, 1, 1)
    assert (tally.precision, tally.recall, tally.f1) == (0.5, 0.5, 0.5)


class Fixed:
    """An extractor that proposes the same items whatever it reads."""

    name, version = "fixed", "fixed.v1"

    def __init__(self, items: list[ProposedItem]) -> None:
        self.items = items

    def extract(self, messages, ctx) -> list[ProposedItem]:
        return self.items


def test_results_split_by_channel_and_kind():
    chat = scenario(Expected("line 1", Q, {}))
    email = Scenario("e", "E", "email", chat.messages, DealContext(), [], {})
    result = evaluate(Fixed([proposal(1)]), [chat, email], "dev")
    assert result.channels() == ["chat", "email"]
    assert result.tally(channel="chat").hits == 1
    assert result.tally(channel="email").false_positives == 1
    assert result.tally(kind=ItemKind.PASS).proposed == 0


def test_the_report_shows_details_for_dev_only():
    items = [proposal(2)]
    dev = evaluate(Fixed(items), [scenario(Expected("line 1", Q, {}, "a note"))], "dev")
    held = evaluate(Fixed(items), [scenario(Expected("line 1", Q, {}, "a note"))], "held_out")
    report = render([dev, held])
    dev_part, held_part = report.split("on the held_out set")
    assert "a note" in dev_part and "«text»" in dev_part and "(below 0.9)" in dev_part
    assert "a note" not in held_part and "«" not in held_part and "line 1" not in held_part


def test_the_report_says_when_a_set_is_empty():
    assert "No scenarios in this set yet." in render([evaluate(Fixed([]), [], "held_out")])


def test_rule_precision_on_the_held_out_set():
    """The bar (SPEC §2, §9): rule precision ≥ 0.9 on chats and on emails, held-out set.

    Skipped until the held-out set exists. The failure message gives numbers only."""
    scenarios = load_set(GOLDEN / "held_out")
    if not scenarios:
        pytest.skip("no held-out golden scenarios yet (golden/held_out/, see golden/README.md)")
    result = evaluate(RuleExtractor(), scenarios, "held_out")
    assert result.channels() == ["chat", "email"], "the held-out set needs chats and emails"
    for channel in result.channels():
        tally = result.tally(channel=channel)
        precision = tally.precision if tally.precision is not None else 1.0
        assert precision >= PRECISION_BAR, (
            f"{channel}: precision {precision:.2f} "
            f"({tally.hits} hits of {tally.proposed} proposed); bar is {PRECISION_BAR}"
        )


def test_rule_precision_on_the_dev_set():
    """A floor under tuning: the dev set flatters the rules (they were tuned on it), but a
    change that drops even its precision below the bar has broken something."""
    result = evaluate(RuleExtractor(), load_set(GOLDEN / "dev"), "dev")
    for channel in result.channels():
        tally = result.tally(channel=channel)
        assert tally.precision is not None and tally.precision >= PRECISION_BAR, (
            channel,
            tally.precision,
        )
