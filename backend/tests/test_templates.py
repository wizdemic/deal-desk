"""Next-step wording and drafts rendered from the Jinja templates (SPEC F0.9, step 6c)."""

import pytest
from jinja2 import UndefinedError
from jinja2.exceptions import SecurityError

from dealdesk.models.next_steps import RuleId
from dealdesk.templates import _env, ago, and_list, clip, quote, render

NAMES = {
    "deal": "Bluepine Sync",
    "broker": "Nigel Ang",
    "buyer": "Ava Lindqvist",
    "seller": None,
    "deal_names": [],
}


def r1(**params: object) -> dict:
    base = {
        "waiting_for": "reply",
        "asked": "message",
        "since": "2027-01-15T09:00:00+00:00",
        "hours": 63,
        "note": None,
        "topic": None,
    }
    return {**NAMES, **base, **params}


# --- R1 -----------------------------------------------------------------------------------------


def test_r1_question_names_the_topic_and_quotes_it_in_the_draft():
    out = render(
        RuleId.R1,
        r1(asked="diligence_question", topic="churn", note="What's monthly churn?\nAnd NRR?"),
    )
    assert out.wording == "Ava Lindqvist asked about churn 63 hours ago and hasn't had a reply"
    assert out.draft == (
        "Hi Ava,\n\n"
        "Thanks for your question about churn on Bluepine Sync:\n\n"
        "> What's monthly churn?\n> And NRR?\n\n"
        "[Your answer.]\n\n"
        "Best,\nNigel"
    )


def test_r1_message_without_a_note_ends_the_sentence():
    out = render(RuleId.R1, r1(hours=100))
    assert out.wording == "Ava Lindqvist messaged 4 days ago and hasn't had a reply"
    assert "Thanks for your message on Bluepine Sync.\n\n[Your answer.]" in out.draft


def test_r1_call_request_suggests_a_time():
    out = render(RuleId.R1, r1(asked="call_requested"))
    assert out.wording == "Ava Lindqvist asked for a call 63 hours ago and hasn't heard back"
    assert "would [day and time] work for you?" in out.draft


def test_r1_promise_quotes_what_the_broker_said():
    out = render(
        RuleId.R1, r1(waiting_for="promise", asked="open_ask_on_broker", note="I'll send the P&L")
    )
    assert out.wording == (
        "You told Ava Lindqvist you'd get back to them 63 hours ago (\"I'll send the P&L\")"
    )
    assert "as promised:\n\n> I'll send the P&L\n\n[Add what you promised here.]" in out.draft


# --- R3, R5, R7, R8 -----------------------------------------------------------------------------


def test_r3_names_who_wants_the_first_item_and_counts_them_for_the_seller():
    context = {
        **NAMES,
        "buyer": None,
        "items": [
            {"label": "P&L (24 months)", "days": 9, "buyers": ["Ava Lindqvist", "Ben Hartlow"]},
            {"label": "Bank statements", "days": 6, "buyers": []},
        ],
        "blockers": [
            {"description": "No access to the ads account", "days": 12, "buyers": ["Ben Hartlow"]}
        ],
    }
    out = render(RuleId.R3, context)
    assert out.wording == (
        "Chase the seller for P&L (24 months), wanted by Ava Lindqvist and Ben Hartlow, "
        "and 2 more: overdue up to 12 days"
    )
    assert out.draft.startswith("Hi there,\n\nA quick nudge on Bluepine Sync.")
    assert (
        "- P&L (24 months) (requested 9 days ago; 2 buyers are waiting on it)\n"
        "- Bank statements (requested 6 days ago)\n"
        "- No access to the ads account (open for 12 days; 1 buyer is waiting on it)\n\n"
        "Could you send them over this week"
    ) in out.draft
    assert "Ava" not in out.draft and "Ben" not in out.draft  # the seller isn't told who


def test_r3_without_buyers_and_a_blocker_first_when_there_are_no_items():
    context = {
        **NAMES,
        "items": [],
        "blockers": [
            {"description": "Seller away", "days": 6, "buyers": []},
            {"description": "No ads access", "days": 9, "buyers": []},
        ],
    }
    assert render(RuleId.R3, context).wording == (
        "Chase the seller for Seller away and 1 more: overdue up to 9 days"
    )


def test_r3_one_item_reads_in_the_singular_and_greets_the_seller():
    context = {
        **NAMES,
        "seller": "Priya Raman",
        "items": [{"label": "Tax returns", "days": 1, "buyers": ["Ava Lindqvist"]}],
        "blockers": [],
    }
    out = render(RuleId.R3, context)
    assert (
        out.wording
        == "Chase the seller for Tax returns, wanted by Ava Lindqvist: overdue up to 1 day"
    )
    assert out.draft.startswith("Hi Priya,")
    assert "and this is still outstanding" in out.draft
    assert "Could you send it over" in out.draft


def test_r5_names_each_theme_and_asks_about_the_top_one():
    reasons = [
        {"reason": "valuation", "count": 4},
        {"reason": "owner_dependence", "count": 3},
        {"reason": "timing", "count": 3},
    ]
    out = render(RuleId.R5, {**NAMES, "buyer": None, "reasons": reasons})
    assert out.wording == (
        "Talk to the seller about valuation (4 passes), owner dependence (3 passes) "
        "and timing (3 passes) in the last 3 weeks"
    )
    assert "4 buyers passed for the same reason (valuation)" in out.draft
    assert "whether the asking price still matches what buyers will pay" in out.draft
    assert "3 buyers also raised timing, so I'd like to cover timing" in out.draft


def test_r7_and_r8_have_wording_but_no_draft():
    r7 = render(RuleId.R7, {**NAMES, "buyer": None, "quiet_days": 15, "last_signal": None})
    assert r7.wording == "No new NDA or buyer-initiated contact in 15 days: review the listing copy"
    assert r7.draft is None

    one_deal = {**NAMES, "touches": 2, "deal_ids": [1], "deal_names": ["Bluepine Sync"]}
    assert render(RuleId.R8, one_deal).wording == (
        "Hold off on Ava Lindqvist: the firm reached out 2 times in the last 7 days"
    )
    two_deals = {**one_deal, "touches": 3, "deal_names": ["Bluepine Sync", "Mosswick SEO"]}
    r8 = render(RuleId.R8, two_deals)
    assert r8.wording == (
        "Hold off on Ava Lindqvist: the firm reached out 3 times in the last 7 days "
        "across Bluepine Sync and Mosswick SEO"
    )
    assert r8.draft is None


# --- safety -------------------------------------------------------------------------------------


def test_a_missing_name_is_an_error_not_a_blank():
    context = r1()
    del context["buyer"]
    with pytest.raises(UndefinedError):
        render(RuleId.R1, context)


def test_templates_cannot_reach_python_internals():
    # What a hostile "my voice" template would try.
    with pytest.raises(SecurityError):
        _env.from_string("{{ deal.__class__.__mro__ }}").render(deal="x")


# --- filters ------------------------------------------------------------------------------------


def test_filters():
    assert (ago(49), ago(71), ago(72), ago(170)) == (
        "49 hours ago",
        "71 hours ago",
        "3 days ago",
        "7 days ago",
    )
    assert clip("short") == "short"
    assert clip("one two three four", limit=10) == "one two…"
    assert quote("  first\n\nsecond  ") == "> first\n>\n> second"
    assert (and_list(["a"]), and_list(["a", "b"]), and_list(["a", "b", "c"])) == (
        "a",
        "a and b",
        "a, b and c",
    )
