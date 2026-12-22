"""The shorthand parser on its own: text in, structured entry out (no database)."""

import pytest

from dealdesk.models.events import Channel, Direction, EventType, PassReason
from dealdesk.quicklog.parser import Kind, parse


def kinds(line: str) -> list[Kind]:
    return [t.kind for t in parse(line).tokens]


# --- the SPEC F0.3 examples ------------------------------------------------------------------


def test_call_with_question_topic():
    entry = parse("@daniel #acme-saas call in q:churn")
    assert (entry.buyer, entry.deal) == ("daniel", "acme-saas")
    assert (entry.type, entry.direction, entry.channel) == (
        EventType.CALL,
        Direction.INBOUND,
        Channel.PHONE,
    )
    assert entry.topic == "churn"
    assert entry.ok


def test_pass_with_reason_and_note():
    entry = parse('@priya #larkfield pass:valuation "too pricey at 4x"')
    assert (entry.type, entry.pass_reason) == (EventType.PASS, PassReason.VALUATION)
    assert entry.direction is Direction.INBOUND  # buyers pass
    assert entry.note == "too pricey at 4x"
    assert entry.ok


def test_message_out_via_chat():
    entry = parse("@sam #widgetco msg out via:whatsapp")
    assert (entry.type, entry.direction, entry.channel) == (
        EventType.MESSAGE,
        Direction.OUTBOUND,
        Channel.WHATSAPP,
    )


# --- event types and defaults ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "type_", "direction", "channel"),
    [
        ("@a #d call", EventType.CALL, Direction.OUTBOUND, Channel.PHONE),
        ("@a #d msg", EventType.MESSAGE, Direction.OUTBOUND, Channel.PLATFORM),
        ("@a #d meeting", EventType.MEETING, Direction.OUTBOUND, Channel.PLATFORM),
        ("@a #d nda", EventType.NDA_SIGNED, Direction.INBOUND, Channel.PLATFORM),
        ("@a #d offer:250k", EventType.OFFER, Direction.INBOUND, Channel.PLATFORM),
        ("@a #d q:churn", EventType.DILIGENCE_QUESTION, Direction.INBOUND, Channel.PLATFORM),
        ("@a #d msg in via:email", EventType.MESSAGE, Direction.INBOUND, Channel.EMAIL),
    ],
)
def test_types_and_defaults(line, type_, direction, channel):
    entry = parse(line)
    assert (entry.type, entry.direction, entry.channel) == (type_, direction, channel)


@pytest.mark.parametrize(
    ("text", "amount"),
    [("250k", 250_000), ("1.2m", 1_200_000), ("250000", 250_000), ("$250,000", 250_000)],
)
def test_offer_amounts(text, amount):
    assert parse(f"@a #d offer:{text}").amount == amount


def test_hyphenated_pass_reason_and_topic():
    entry = parse("@a #d pass:financials-unverified")
    assert entry.pass_reason is PassReason.FINANCIALS_UNVERIFIED
    assert parse("@a #d q:owner-hours").topic == "owner hours"


def test_text_alone_is_a_note():
    entry = parse('#d "seller says Q4 was slow"')
    assert (entry.type, entry.direction, entry.channel) == (EventType.NOTE, None, None)
    assert entry.ok


def test_case_is_ignored_but_text_kept():
    entry = parse("@Daniel #Acme-SaaS CALL")
    assert (entry.buyer, entry.deal, entry.type) == ("daniel", "acme-saas", EventType.CALL)
    assert entry.tokens[0].text == "@Daniel"


# --- nothing is dropped ----------------------------------------------------------------------


def test_unknown_words_join_the_note_and_are_flagged():
    entry = parse("@a #d call about the lease")
    assert entry.note == "about the lease"
    assert [t.problem is not None for t in entry.tokens] == [False, False, False, True, True, True]
    assert entry.ok  # flagged words don't block saving


def test_note_keeps_typed_order():
    assert parse('@a #d msg hello "quoted part" bye').note == "hello quoted part bye"


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("@a #d offer", "needs an amount"),
        ("@a #d offer:lots", "amount like"),
        ("@a #d pass", "needs a reason"),
        ("@a #d pass:smelly", "unknown pass reason"),
        ("@a #d call via:pigeon", "unknown channel"),
        ("@a #d call funds:400k-cash", "slice 2"),
        ("@a #d call next:founder-call", "step 6"),
        ("@a #d call q:", "needs a value"),
        ("@ #d call", "needs a buyer name"),
    ],
)
def test_unusable_tokens_explain_themselves(line, message):
    entry = parse(line)
    problems = [t.problem for t in entry.tokens if t.problem]
    assert any(message in p for p in problems), problems
    assert any(t.text in (entry.note or "") for t in entry.tokens if t.problem)


def test_a_second_buyer_is_refused_and_kept():
    entry = parse("@a @b #d call")
    assert entry.buyer == "a"
    assert entry.tokens[1].kind is Kind.UNKNOWN
    assert "only one buyer" in entry.tokens[1].problem
    assert entry.note == "@b"


def test_unclosed_quote_runs_to_the_end():
    assert parse('@a #d msg "still typing').note == "still typing"


def test_curly_quotes_work():
    assert parse("@a #d msg “sent the deck”").note == "sent the deck"


def test_token_offsets_point_at_the_text():
    line = '@a #deal-x call "hi there"'
    for token in parse(line).tokens:
        assert line[token.start : token.end] == token.text


# --- entries that can't be saved -------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("", "Say what happened"),
        ("@a #d", "Say what happened"),
        ("call", "Add a buyer"),
        ("#d pass:valuation", "needs both @buyer and #deal"),
        ("@a offer:200k", "needs both @buyer and #deal"),
        ('#d "x" via:email', "no direction or channel"),
    ],
)
def test_incomplete_entries(line, message):
    entry = parse(line)
    assert not entry.ok
    assert any(message in p for p in entry.problems), entry.problems


def test_buyer_only_message_is_fine():
    assert parse("@a msg").ok  # a touch with no deal still counts towards collisions (R8)
