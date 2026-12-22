"""The chat-export parser (SPEC F0.4): both phone formats, dates and times, continuation lines,
attachments, system notices, and stable ids for de-duplication. All names are fictional."""

from datetime import UTC, datetime

from dealdesk.importers.chat_export import MAX_BYTES, parse_chat_export

ANDROID = """\
22/12/2026, 09:58 - Messages and calls are end-to-end encrypted.
22/12/2026, 14:05 - Dana Whitfield: Hi, is the churn figure monthly or annual?
22/12/2026, 14:20 - Nigel: Monthly. I'll get the cohort export from the seller.
Should be with you by Friday.
23/12/2026, 08:01 - Dana Whitfield: <Media omitted>
23/12/2026, 08:02 - Dana Whitfield: IMG-20261223-WA0003.jpg (file attached)
Our proof of funds
"""

IPHONE = """\
[12/22/26, 2:05:12\u202fPM] \u200eDana Whitfield: Hi, is the churn figure monthly?
[12/22/26, 2:20:40\u202fPM] Nigel: Monthly.\u200e <This message was edited>
[12/23/26, 8:01:00\u202fAM] Dana Whitfield: \u200e<attached: 00000012-PnL-2026.pdf>
[12/23/26, 12:30:00\u202fAM] Dana Whitfield: This message was deleted
"""


def parse(text: str, **kwargs) -> object:
    return parse_chat_export(text.encode(), **kwargs)


def test_android_export():
    chat = parse(ANDROID)
    assert chat.problems == []
    assert chat.skipped == 1  # the encryption notice
    assert [m.sender for m in chat.messages] == ["Dana Whitfield", "Nigel", "Dana Whitfield"] + [
        "Dana Whitfield"
    ]
    first = chat.messages[0]
    assert first.line == 2
    assert first.sent_at == datetime(2026, 12, 22, 14, 5, tzinfo=UTC)
    assert first.text == "Hi, is the churn figure monthly or annual?"
    assert first.attachment is None


def test_continuation_lines_join_the_message_above():
    reply = parse(ANDROID).messages[1]
    assert (
        reply.text
        == "Monthly. I'll get the cohort export from the seller.\nShould be with you by Friday."
    )
    assert reply.line == 3


def test_android_attachments():
    omitted, attached = parse(ANDROID).messages[2:]
    assert (omitted.text, omitted.attachment) == ("", "")
    assert (attached.text, attached.attachment) == ("Our proof of funds", "IMG-20261223-WA0003.jpg")


def test_iphone_export():
    chat = parse(IPHONE)
    assert chat.problems == []
    assert chat.skipped == 1  # the deleted message
    question, reply, pdf = chat.messages
    assert question.sender == "Dana Whitfield"  # the invisible mark before the name is gone
    assert question.sent_at == datetime(2026, 12, 22, 14, 5, 12, tzinfo=UTC)  # month-first, PM
    assert reply.text == "Monthly."  # the edited marker is dropped
    assert (pdf.text, pdf.attachment) == ("", "00000012-PnL-2026.pdf")
    assert pdf.sent_at == datetime(2026, 12, 23, 8, 1, tzinfo=UTC)


def test_twelve_am_is_midnight():
    chat = parse("[12/22/26, 12:30:00 AM] Dana: late\n[12/22/26, 12:30:00 PM] Dana: lunch\n")
    assert [m.sent_at.hour for m in chat.messages] == [0, 12]


def test_year_first_dates():
    chat = parse("2026-12-22, 14:05 - Dana: hello\n")
    assert chat.messages[0].sent_at == datetime(2026, 12, 22, 14, 5, tzinfo=UTC)


def test_dates_that_read_both_ways_need_the_broker():
    text = "03/04/2026, 10:00 - Dana: hello\n05/04/2026, 11:00 - Dana: again\n"
    unsure = parse(text)
    assert unsure.needs_date_order and unsure.messages == []
    assert parse(text, day_first=True).messages[0].sent_at.month == 4
    assert parse(text, day_first=False).messages[0].sent_at.month == 3


def test_one_unambiguous_date_settles_the_file():
    text = "03/04/2026, 10:00 - Dana: hello\n13/04/2026, 11:00 - Dana: again\n"
    chat = parse(text)
    assert not chat.needs_date_order
    assert chat.messages[0].sent_at == datetime(2026, 4, 3, 10, 0, tzinfo=UTC)


def test_mixed_date_orders_are_refused():
    chat = parse("13/04/2026, 10:00 - Dana: a\n04/13/2026, 11:00 - Dana: b\n")
    assert chat.messages == []
    assert "day-first and some month-first" in chat.problems[0]


def test_impossible_dates_are_reported_not_guessed():
    chat = parse(
        "31/02/2026, 10:00 - Dana: a\n01/03/2026, 25:00 - Dana: b\n13/03/2026, 10:00 - Dana: c\n"
    )
    assert [m.text for m in chat.messages] == ["c"]
    assert chat.problems == [
        "Line 1: the date or time can't be read.",
        "Line 2: the date or time can't be read.",
    ]


def test_text_before_the_first_message_is_a_problem():
    chat = parse("Chat with Dana\n22/12/2026, 14:05 - Dana: hello\n")
    assert chat.problems == ["Line 1: doesn't look like a chat message."]
    assert len(chat.messages) == 1


def test_not_a_chat_export():
    assert parse("just some notes\nnothing dated\n").problems[0] == (
        "Line 1: doesn't look like a chat message."
    )
    assert parse("").problems == ["No messages found: is this a chat export?"]
    assert parse_chat_export(b"\xff\xfe\x00junk").problems == [
        "This file isn't UTF-8 text: is it a chat export?"
    ]


def test_files_over_the_limit_are_refused():
    chat = parse_chat_export(b"x" * (MAX_BYTES + 1))
    assert chat.messages == [] and "over 2 MB" in chat.problems[0]


def test_senders_with_counts_and_phone_numbers():
    chat = parse(
        "22/12/2026, 14:05 - +65 9123 4567: hi\n"
        "22/12/2026, 14:06 - +65 9123 4567: are you there?\n"
        "22/12/2026, 14:10 - Nigel: yes\n"
    )
    assert [(s.label, s.messages, s.is_phone) for s in chat.senders] == [
        ("+65 9123 4567", 2, True),
        ("Nigel", 1, False),
    ]


def test_ids_are_stable_across_overlapping_exports():
    earlier = parse(ANDROID)
    later = parse(ANDROID + "24/12/2026, 10:00 - Dana Whitfield: Any news?\n")
    assert [m.external_id for m in later.messages[:4]] == [m.external_id for m in earlier.messages]
    assert len({m.external_id for m in later.messages}) == 5


def test_identical_messages_get_different_ids():
    chat = parse("22/12/2026, 14:05 - Dana: ok\n22/12/2026, 14:05 - Dana: ok\n")
    first, second = chat.messages
    assert first.external_id != second.external_id
