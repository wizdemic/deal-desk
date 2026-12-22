"""The extractor core (SPEC F0.5): text helpers, the quote check, and the rule extractor's frame.

No database: extractors read plain messages, so these tests are pure.
"""

from datetime import UTC, datetime

import pytest

from dealdesk.extract.items import (
    DealContext,
    InputMessage,
    ItemKind,
    ProposedItem,
    quote_check,
)
from dealdesk.extract.rules import VERSION, RuleExtractor
from dealdesk.extract.text import find_money, find_phrases, near, quote

AT = datetime(2027, 1, 12, 9, 30, tzinfo=UTC)


def message(text: str, line: int = 1, role="buyer", attachment=None) -> InputMessage:
    return InputMessage(f"line {line}", role, AT, text, attachment)


def item(matched: str, line: int = 1, **fields) -> ProposedItem:
    defaults = {"kind": ItemKind.DILIGENCE_QUESTION, "payload": {"topic": "churn"}}
    return ProposedItem(
        matched_text=matched, line_ref=f"line {line}", extractor=VERSION, **(defaults | fields)
    )


# --- phrases ---------------------------------------------------------------------------------


def test_phrases_match_whole_words_only():
    text = "Can I pass on the password? We'll Pass."
    assert [f.text for f in find_phrases(text, ("pass",))] == ["pass", "Pass"]
    assert find_phrases("He'll loiter", ("loi",)) == []


def test_phrases_match_curly_apostrophes():
    assert [f.text for f in find_phrases("We’ll pass, thanks", ("we'll pass",))] == ["We’ll pass"]


def test_phrases_take_any_spacing_and_prefer_the_longer_one():
    text = "Sending a letter of\nintent, or a call?"
    found = find_phrases(text, ("letter of intent", "call", "a call"))
    assert [f.text for f in found] == ["letter of\nintent", "a call"]
    assert text[found[0].start : found[0].end] == "letter of\nintent"


def test_near_finds_the_closest_phrase_within_reach():
    text = "We have $400k in cash set aside, and revenue of $1m."
    money = find_money(text)
    assert near(text, money[0], ("cash", "revenue")).text == "cash"
    assert near(text, money[1], ("cash",), chars=10) is None


def test_quote_runs_from_the_first_span_to_the_last():
    text = "We'll offer $230k for it."
    offer, amount = find_phrases(text, ("offer",))[0], find_money(text)[0]
    assert quote(text, offer, amount) == "offer $230k"


# --- money -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "amount", "marked"),
    [
        ("$400k", 400_000, True),
        ("400,000", 400_000, False),
        ("$1.2m", 1_200_000, True),
        ("0.4M", 400_000, False),
        ("USD 250,000", 250_000, True),
        ("250k dollars", 250_000, True),
        ("$5", 5, True),
        ("1.5 million", 1_500_000, False),
        ("four hundred grand", 400_000, True),
        ("half a million", 500_000, False),
        ("two hundred and fifty thousand dollars", 250_000, True),
        ("a million", 1_000_000, False),
        ("one hundred twenty-five thousand", 125_000, False),
    ],
)
def test_money_is_read_however_its_written(text, amount, marked):
    (money,) = find_money(f"About {text}, give or take.")
    assert (money.amount, money.currency_marked, money.text) == (amount, marked, text)


@pytest.mark.parametrize(
    "text",
    [
        "It trades at 4x profit",
        "Founded in 2027",
        "We'd want 12 months of data",
        "Margins are 30% now",
        "I've bought 3 deals",
        "Call me on +65 9123 4567",
        "On 03/04/2026 at 14:05",
        "Four of them, maybe five",
        "Q4 was strong",
    ],
)
def test_numbers_that_arent_money_are_left_alone(text):
    assert find_money(text) == []


def test_a_range_is_two_amounts_in_order():
    found = find_money("Somewhere between $250k-$300k, or 280,000.")
    assert [m.amount for m in found] == [250_000, 300_000, 280_000]


def test_money_keeps_its_place_for_quoting():
    text = "We've put aside about four hundred grand."
    (money,) = find_money(text)
    assert text[money.start : money.end] == "four hundred grand"


# --- the quote check -------------------------------------------------------------------------


def test_a_quote_from_the_message_passes():
    messages = [message("Quick one: what's the churn\n  rate?")]
    (checked,) = quote_check([item("what's the CHURN rate?")], messages)
    assert checked.needs_review is False  # case and line breaks aside


def test_a_quote_from_an_attachment_name_passes():
    messages = [message("", attachment="P&L 2026.pdf")]
    (checked,) = quote_check([item("P&L 2026.pdf", kind=ItemKind.DOCUMENT)], messages)
    assert checked.needs_review is False


@pytest.mark.parametrize(
    ("quoted", "line"),
    [
        ("what's the retention?", 1),  # not what was said
        ("what's the churn", 2),  # no such message
        ("   ", 1),  # nothing quoted
    ],
)
def test_an_item_that_doesnt_quote_its_message_goes_to_review(quoted, line):
    messages = [message("What's the churn rate?")]
    (checked,) = quote_check([item(quoted, line)], messages)
    assert checked.needs_review is True


# --- the rule extractor ----------------------------------------------------------------------


def test_the_rule_extractor_runs_each_detector_on_each_message_in_order():
    def questions(m: InputMessage, ctx: DealContext) -> list[ProposedItem]:
        return [item(m.text, int(m.line_ref.split()[1]))] if "?" in m.text else []

    def invented(m: InputMessage, ctx: DealContext) -> list[ProposedItem]:
        return [item("something never said", int(m.line_ref.split()[1]))]

    extractor = RuleExtractor((questions, invented))
    messages = [message("Churn?", 1), message("Thanks", 2)]
    found = extractor.extract(messages, DealContext())
    assert [(i.line_ref, i.matched_text, i.needs_review) for i in found] == [
        ("line 1", "Churn?", False),
        ("line 1", "something never said", True),  # the quote check caught it
        ("line 2", "something never said", True),
    ]
    assert (extractor.name, extractor.version) == ("rules", "rules_extractor.v2")


def test_with_no_detectors_it_proposes_nothing():
    assert RuleExtractor(()).extract([message("We'll offer $230k")], DealContext()) == []
