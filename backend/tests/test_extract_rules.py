"""The rule detectors (SPEC F0.5), one message at a time: what each finds, and the traps it
must not fall into. Precision first: a missed item the broker logs by hand; an invented one
costs their trust.
"""

from datetime import UTC, datetime

import pytest

from dealdesk.extract.items import DealContext, InputMessage, ItemKind
from dealdesk.extract.rules import RuleExtractor
from dealdesk.extract.rules.acquisitions import past_acquisitions
from dealdesk.extract.rules.money import funds, offers
from dealdesk.extract.rules.passes import passes
from dealdesk.extract.rules.questions import diligence_questions

AT = datetime(2027, 1, 12, 9, 30, tzinfo=UTC)
CTX = DealContext()


def said(text: str, role="buyer") -> InputMessage:
    return InputMessage("line 1", role, AT, text)


# --- diligence questions ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "topic", "quoted"),
    [
        (
            "Is the churn figure monthly or annual?",
            "churn",
            "Is the churn figure monthly or annual?",
        ),
        (
            "Thanks. What's the blended CAC across channels?",
            "cac",
            "What's the blended CAC across channels?",
        ),
        (
            "Can you share the last 12 months of P&L.",
            "financials",
            "Can you share the last 12 months of P&L.",
        ),
        (
            "How many hours a week does the owner put in?",
            "owner hours",
            "How many hours a week does the owner put in?",
        ),
        (
            "Who are the main suppliers, and is there a contract?",
            "supplier",
            "Who are the main suppliers, and is there a contract?",
        ),
        ("what’s the organic traffic doing", "seo", "what’s the organic traffic doing"),
    ],
)
def test_a_buyer_asking_about_a_topic_is_a_question(text, topic, quoted):
    (item,) = diligence_questions(said(text), CTX)
    assert (item.kind, item.payload["topic"], item.matched_text) == (
        ItemKind.DILIGENCE_QUESTION,
        topic,
        quoted,
    )
    assert item.needs_review is False


def test_each_question_sentence_is_one_item_with_all_its_topics():
    text = "Great call. What's MRR and churn? Also, how much is ad spend?"
    found = diligence_questions(said(text), CTX)
    assert [(i.payload["topic"], i.payload["topics"]) for i in found] == [
        ("revenue", ["revenue", "churn"]),
        ("ad spend", ["ad spend"]),
    ]


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("What's the churn like?", "broker"),  # the broker asking isn't buyer diligence
        ("Churn has been flat at 3%.", "buyer"),  # a statement
        ("How was your weekend?", "buyer"),  # a question, no topic
        ("Thanks for the P&L, very helpful!", "buyer"),  # a topic, not asked
        ("I'll check the churn numbers tonight. Speak soon?", "buyer"),  # "?" in another sentence
    ],
)
def test_not_a_diligence_question(text, role):
    assert diligence_questions(said(text, role), CTX) == []


# --- offers ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "amount", "loi", "quoted"),
    [
        ("We'd like to offer $230k for the business.", 230_000, False, "offer $230k"),
        ("Happy to put an LOI in at 250,000 USD.", 250_000, True, "LOI in at 250,000 USD"),
        ("Would the seller take $1.1m?", 1_100_000, False, "Would the seller take $1.1m"),
        ("We can do four hundred grand, all cash.", 400_000, False, "We can do four hundred grand"),
    ],
)
def test_an_amount_with_an_offer_word_is_an_offer(text, amount, loi, quoted):
    (item,) = offers(said(text), CTX)
    assert (item.payload, item.matched_text, item.needs_review) == (
        {"amount": amount, "loi": loi},
        quoted,
        False,
    )


def test_a_range_is_offered_at_its_low_end_for_review():
    (item,) = offers(said("We could offer somewhere in $250k-$300k."), CTX)
    assert (item.payload["amount"], item.matched_text, item.needs_review) == (
        250_000,
        "offer somewhere in $250k-$300k",
        True,
    )


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("We'll offer $230k", "broker"),  # the broker's words aren't the buyer's offer
        ("At $400k ARR, what multiple are you expecting for an offer?", "buyer"),  # revenue
        ("Before we make an offer, can I see the P&L?", "buyer"),  # no amount
        ("The asking is $300k, we're thinking about an offer.", "buyer"),  # the asking price
        ("Revenue of $1.2m is great; we'll put an offer together.", "buyer"),
        ("We have $500k set aside.", "buyer"),  # funds, not an offer
    ],
)
def test_not_an_offer(text, role):
    assert offers(said(text, role), CTX) == []


# --- funds -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "amount", "financing", "quoted"),
    [
        ("We have about $500k in cash ready to go.", 500_000, "cash", "$500k in cash"),
        (
            "We've put aside about four hundred grand, rest we'd finance.",
            400_000,
            "mixed",
            "put aside about four hundred grand",
        ),
        (
            "Our SBA loan is pre-approved for 1.5 million.",
            1_500_000,
            "loan",
            "loan is pre-approved for 1.5 million",
        ),
        ("Proof of funds for $750k attached.", 750_000, None, "Proof of funds for $750k"),
    ],
)
def test_an_amount_near_a_fund_word_is_funds(text, amount, financing, quoted):
    (item,) = funds(said(text), CTX)
    assert (item.kind, item.payload, item.matched_text) == (
        ItemKind.FUNDS,
        {"amount": amount, "financing_type": financing},
        quoted,
    )


@pytest.mark.parametrize(
    "text",
    [
        "The business does $400k ARR with cash in the bank.",  # the SPEC's "$400k ARR" case
        "Cash flow of $120k a year looks thin.",
        "Revenue of $1.2m, funded by the founder.",
        "We'll offer $230k cash.",  # an offer, not funds
        "We have plenty of cash.",  # no amount
        "It has 5k subscribers and some cash.",  # a count, not money... near "cash"
    ],
)
def test_not_funds(text):
    assert funds(said(text), CTX) == []


def test_only_buyers_have_funds():
    assert funds(said("The seller has $500k in cash", role="broker"), CTX) == []


# --- passes ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "reason", "quoted"),
    [
        (
            "Going to step back. Too much revenue depends on one customer.",
            "customer_concentration",
            "Going to step back.",
        ),
        (
            "We’ll pass, the price is too high for us at 4x.",
            "valuation",
            "We’ll pass, the price is too high for us at 4x.",
        ),
        (
            "Not for us: the supplier is a single source in one country.",
            "supplier_dependence",
            "Not for us: the supplier is a single source in one country.",
        ),
        (
            "We'll pass for now. Timing isn't right, we're closing another deal.",
            "timing",
            "We'll pass for now.",
        ),
        (
            "Not the right time for us. We're closing another acquisition.",
            "timing",
            "Not the right time for us.",
        ),
    ],
)
def test_a_pass_phrase_is_a_pass_with_the_best_scoring_reason(text, reason, quoted):
    (item,) = passes(said(text), CTX)
    assert (item.kind, item.payload["reason"], item.matched_text, item.needs_review) == (
        ItemKind.PASS,
        reason,
        quoted,
        False,
    )


@pytest.mark.parametrize(
    "text",
    [
        "We'll pass. Thanks for your time.",  # no reason words
        "We'll pass: the price is high and the numbers don't add up.",  # a tie
    ],
)
def test_a_pass_with_no_clear_reason_is_other_for_review(text):
    (item,) = passes(said(text), CTX)
    assert (item.payload["reason"], item.needs_review) == ("other", True)


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("I'll pass it on to the seller.", "buyer"),  # handing on, not passing
        ("Can you pass this to the seller?", "buyer"),
        ("Let's step back and look at the numbers.", "buyer"),
        ("If the churn is real we'd walk away, but it looks fine.", "buyer"),
        ("We'll pass, sadly the price is too high.", "broker"),  # the broker relaying
        ("The password is in the doc.", "buyer"),
    ],
)
def test_not_a_pass(text, role):
    assert passes(said(text, role), CTX) == []


# --- past acquisitions -----------------------------------------------------------------------


def test_a_buyer_who_has_bought_before_is_a_claim_for_review():
    text = "Some context: I've bought two SaaS apps before. Happy to talk."
    (item,) = past_acquisitions(said(text), CTX)
    assert (item.kind, item.matched_text, item.needs_review) == (
        ItemKind.PAST_ACQUISITION,
        "Some context: I've bought two SaaS apps before.",
        True,
    )


@pytest.mark.parametrize(
    "text",
    [
        "I bought the product last year and loved it.",
        "How many customers acquired last month?",
        "Have you bought a business before?",
    ],
)
def test_not_a_past_acquisition(text):
    assert past_acquisitions(said(text), CTX) == []


# --- all together ----------------------------------------------------------------------------


def test_one_message_can_hold_several_items_each_quoted():
    text = (
        "I've acquired three stores in our portfolio. We have $600k set aside. "
        "What's the refund rate? We'd offer $420k if it checks out."
    )
    found = RuleExtractor().extract([said(text)], CTX)
    assert [(i.kind, i.needs_review) for i in found] == [
        (ItemKind.DILIGENCE_QUESTION, False),
        (ItemKind.OFFER, False),
        (ItemKind.FUNDS, False),
        (ItemKind.PAST_ACQUISITION, True),
    ]
    assert all(i.matched_text in text for i in found)
    assert [i.payload.get("amount") for i in found] == [None, 420_000, 600_000, None]


# --- v2: what the dev golden set showed was missing or wrong (rules.v2) ----------------------


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("Who supplies the wax and the jars?", "supplier"),
        ("I'd like to understand the traffic drop in October.", "traffic"),
        ("Help me understand the churn numbers.", "churn"),
    ],
)
def test_v2_questions(text, topic):
    (item,) = diligence_questions(said(text), CTX)
    assert item.payload["topic"] == topic


def test_v2_wanting_to_know_only_counts_as_the_opening():
    assert diligence_questions(said("Thanks, I'd like to understand churn better."), CTX) == []


@pytest.mark.parametrize(
    "text",
    ["I'll pass this to my business partner tonight.", "We'll pass them to our accountant."],
)
def test_v2_passing_something_to_someone_is_not_a_pass(text):
    assert passes(said(text), CTX) == []


def test_v2_revenue_from_a_few_accounts_is_concentration():
    text = "Too much of the revenue comes from two wholesale accounts for us, so we'll pass."
    (item,) = passes(said(text), CTX)
    assert item.payload["reason"] == "customer_concentration"


@pytest.mark.parametrize(
    ("text", "amount", "financing"),
    [
        (
            "We have $1.2M available from our fund, no outside financing needed.",
            1_200_000,
            "investor",
        ),
        ("We'd buy without a loan: $400k in savings.", 400_000, "cash"),
    ],
)
def test_v2_a_fund_word_ruled_out_is_not_claimed(text, amount, financing):
    (item,) = funds(said(text), CTX)
    assert item.payload == {"amount": amount, "financing_type": financing}


def test_v2_an_amount_next_to_a_ruled_out_fund_word_is_not_funds():
    assert funds(said("We'd need no financing for $300k."), CTX) == []


def test_v2_buying_a_business_is_a_past_acquisition():
    text = "We bought a scheduling tool in 2024 and ran it for two years."
    (item,) = past_acquisitions(said(text), CTX)
    assert (item.matched_text, item.needs_review) == (text, True)


@pytest.mark.parametrize(
    "text", ["We bought ads on two networks last year.", "We bought it. The business is great."]
)
def test_v2_buying_something_else_is_not(text):
    assert past_acquisitions(said(text), CTX) == []
