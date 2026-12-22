"""The detectors with dates, and the rest (SPEC F0.5): call requests, promises, reply-channel
requests and documents, plus reading dates relative to when a message was sent.

Messages here are sent on Tuesday 12 January 2027, so "Friday" is the 15th.
"""

from datetime import UTC, date, datetime

import pytest

from dealdesk.extract.dates import find_date, read_date
from dealdesk.extract.items import ChecklistRef, DealContext, InputMessage, ItemKind
from dealdesk.extract.rules import RuleExtractor
from dealdesk.extract.rules.calls import call_requests
from dealdesk.extract.rules.channels import reply_channel_requests
from dealdesk.extract.rules.documents import ALIASES, documents
from dealdesk.extract.rules.promises import promises
from dealdesk.seed.catalog import CHECKLISTS

TUESDAY = datetime(2027, 1, 12, 9, 30, tzinfo=UTC)
CTX = DealContext()


def said(text: str, role="buyer", attachment=None, at=TUESDAY) -> InputMessage:
    return InputMessage("line 1", role, at, text, attachment)


# --- dates -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("phrase", "day"),
    [
        ("Friday", date(2027, 1, 15)),
        ("tomorrow", date(2027, 1, 13)),
        ("end of week", date(2027, 1, 15)),
        ("EOD", date(2027, 1, 12)),
        ("this week", date(2027, 1, 15)),
        ("next week", date(2027, 1, 22)),  # by the end of it
        ("early next week", date(2027, 1, 18)),
        ("the weekend", date(2027, 1, 16)),
        ("end of the month", date(2027, 1, 31)),
        ("the 15th", date(2027, 1, 15)),
        ("20/01", date(2027, 1, 20)),
        ("3 Feb", date(2027, 2, 3)),
        ("in a couple of days", date(2027, 1, 14)),
        ("Thursday morning", date(2027, 1, 14)),
        ("Tuesday", date(2027, 1, 19)),  # said on a Tuesday: next week's
    ],
)
def test_dates_are_read_from_when_the_message_was_sent(phrase, day):
    assert read_date(phrase, TUESDAY) == day


def test_on_a_friday_end_of_week_is_today():
    assert read_date("end of week", datetime(2027, 1, 15, 16, tzinfo=UTC)) == date(2027, 1, 15)


@pytest.mark.parametrize(
    "text",
    ["May I ask about churn?", "We may need longer", "The second call went well", "Around 4pm"],
)
def test_words_that_only_look_like_dates_arent(text):
    assert find_date(text, TUESDAY) is None


# --- call requests ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("Could we jump on a call this week to go through the numbers?", "2027-01-15"),
        ("I'd like to meet the founder before going further.", None),
        ("Can we schedule a call for Thursday?", "2027-01-14"),
    ],
)
def test_a_buyer_asking_to_talk_is_a_call_request(text, day):
    (item,) = call_requests(said(text), CTX)
    assert (item.kind, item.payload, item.matched_text) == (
        ItemKind.CALL_REQUESTED,
        {"date": day},
        text,
    )


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("Thanks for the call yesterday.", "buyer"),
        ("As discussed on the call, here's the P&L.", "buyer"),
        ("We had a call with the seller last week.", "buyer"),
        ("Could we jump on a call this week?", "broker"),  # the broker's own invitation
    ],
)
def test_not_a_call_request(text, role):
    assert call_requests(said(text, role), CTX) == []


# --- promises --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "role", "kind", "what", "due"),
    [
        (
            "Good question. I'll get the figures from the seller and send them by Friday.",
            "broker",
            ItemKind.BROKER_PROMISE,
            "figures from the seller and send them",
            "2027-01-15",
        ),
        (
            "I’ll send the cohort export over tomorrow.",
            "broker",
            ItemKind.BROKER_PROMISE,
            "the cohort export over",
            "2027-01-13",
        ),
        (
            "Let me check with the seller.",
            "broker",
            ItemKind.BROKER_PROMISE,
            "with the seller",
            None,
        ),
        (
            "I'll send proof of funds by end of week.",
            "buyer",
            ItemKind.BUYER_PROMISE,
            "proof of funds",
            "2027-01-15",
        ),
        (
            "Thanks, I'll come back to you by the 20th.",
            "buyer",
            ItemKind.BUYER_PROMISE,
            "",
            "2027-01-20",
        ),
    ],
)
def test_a_promise_keeps_what_and_when(text, role, kind, what, due):
    (item,) = promises(said(text, role), CTX)
    assert (item.kind, item.payload) == (kind, {"what": what, "due": due})


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("Shall I send the P&L?", "broker"),  # a question
        ("I'll send it over, ok?", "broker"),
        ("I'll let you know.", "buyer"),  # a buyer coming back with no date: nothing to chase
        ("Did you say you'll send it?", "buyer"),
        ("I'll pass, thanks.", "buyer"),  # a pass, not a promise
        ("I'll send it by Friday.", "seller"),  # sellers' promises aren't tracked here
    ],
)
def test_not_a_promise(text, role):
    assert promises(said(text, role), CTX) == []


def test_each_promise_sentence_is_one_item():
    text = "I'll check with the seller. I'll send the P&L by Friday."
    found = promises(said(text, "broker"), CTX)
    assert [(i.payload["what"], i.payload["due"]) for i in found] == [
        ("with the seller", None),
        ("the P&L", "2027-01-15"),
    ]


# --- reply-channel requests ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "channel", "address"),
    [
        ("Can you email me the P&L at sam.okoro@example.com?", "email", "sam.okoro@example.com"),
        ("Easier to WhatsApp me on +65 9123 4567.", "whatsapp", "+6591234567"),
        ("Email is better for me, thanks.", "email", None),
        ("Let's keep it here on the platform.", "platform", None),
    ],
)
def test_a_buyer_asking_to_move_channel(text, channel, address):
    (item,) = reply_channel_requests(said(text), CTX)
    assert (item.kind, item.payload) == (
        ItemKind.REPLY_CHANNEL_REQUEST,
        {"channel": channel, "address": address},
    )


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("I'll email you the P&L.", "buyer"),  # the buyer emailing, not asking to be emailed
        ("Email me if anything changes.", "broker"),
        ("Thanks for the email.", "buyer"),
    ],
)
def test_not_a_reply_channel_request(text, role):
    assert reply_channel_requests(said(text, role), CTX) == []


# --- documents -------------------------------------------------------------------------------

CHECKLIST = DealContext(
    checklist=(
        ChecklistRef("pnl_24m", "Accountant-prepared P&L (24 months)"),  # as seeded
        ChecklistRef("mrr_churn_cohorts", "MRR, churn and cohort export"),
        ChecklistRef("tech_stack", "Tech stack and hosting list"),
    )
)


@pytest.mark.parametrize(
    ("role", "file", "item", "direction"),
    [
        ("seller", "P&L 2026.pdf", "pnl_24m", "received"),
        ("seller", "cohorts_2026-q4.csv", "mrr_churn_cohorts", "received"),
        ("broker", "hosting-list.xlsx", "tech_stack", "sent"),
    ],
)
def test_an_attachment_named_like_a_checklist_item(role, file, item, direction):
    (found,) = documents(said("", role, attachment=file), CHECKLIST)
    assert (found.payload["item"], found.payload["direction"], found.matched_text) == (
        item,
        direction,
        file,
    )
    assert found.needs_review is False


def test_every_alias_key_is_a_seeded_checklist_item():
    # Aliases keyed by a name no checklist uses never apply: the P&L's did, once ("pnl").
    seeded = {key for items in CHECKLISTS.values() for key, _ in items}
    assert set(ALIASES) <= seeded


def test_two_checklist_items_matching_is_a_guess_for_review():
    (found,) = documents(said("", "seller", attachment="pnl and churn.pdf"), CHECKLIST)
    assert (found.payload["item"], found.needs_review) == ("pnl_24m", True)


@pytest.mark.parametrize(
    ("role", "file", "ctx"),
    [
        ("seller", "holiday photo.jpg", CHECKLIST),  # matches nothing
        ("seller", "", CHECKLIST),  # media left out of the export
        ("buyer", "P&L 2026.pdf", CHECKLIST),  # a buyer's attachment
        ("seller", "P&L 2026.pdf", CTX),  # no checklist known
    ],
)
def test_not_a_checklist_document(role, file, ctx):
    assert documents(said("", role, attachment=file), ctx) == []


# --- all nine together -----------------------------------------------------------------------


def test_the_rule_extractor_runs_all_detectors_in_order():
    messages = [
        InputMessage(
            "line 1", "buyer", TUESDAY, "What's the churn? Could we jump on a call Friday?"
        ),
        InputMessage("line 2", "broker", TUESDAY, "I'll send the cohort export tomorrow."),
        InputMessage("line 3", "seller", TUESDAY, "", "cohorts.csv"),
    ]
    found = RuleExtractor().extract(messages, CHECKLIST)
    assert [(i.line_ref, i.kind) for i in found] == [
        ("line 1", ItemKind.DILIGENCE_QUESTION),
        ("line 1", ItemKind.CALL_REQUESTED),
        ("line 2", ItemKind.BROKER_PROMISE),
        ("line 3", ItemKind.DOCUMENT),
    ]
    assert not any(i.needs_review for i in found)


# --- v2: what the dev golden set showed was missing (rules.v2) -------------------------------


def test_v2_a_broker_walking_someone_through_is_a_promise():
    (item,) = promises(said("I'll walk you through it on a call tomorrow.", "broker"), CTX)
    assert (item.kind, item.payload["due"]) == (ItemKind.BROKER_PROMISE, "2027-01-13")


def test_v2_something_to_follow_by_a_date_is_a_promise():
    text = "We'd like to offer $1.05M, with an LOI to follow by end of week."
    (item,) = promises(said(text), CTX)
    assert (item.kind, item.payload) == (
        ItemKind.BUYER_PROMISE,
        {"what": "an LOI", "due": "2027-01-15"},
    )


@pytest.mark.parametrize(
    ("text", "role"),
    [("Details to follow.", "broker"), ("The steps to follow are simple.", "buyer")],
)
def test_v2_to_follow_without_a_date_is_not(text, role):
    assert promises(said(text, role), CTX) == []
