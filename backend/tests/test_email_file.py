"""Reading `.eml` files: headers, body, attachments, and taking out what a reply quotes."""

from datetime import UTC, datetime
from email.message import EmailMessage

import pytest

from dealdesk.importers.email_file import MAX_BYTES, CantRead, read_email, strip_quoted

PLAIN = b"""\
From: Dana Whitfield <Dana.Whitfield@Example.com>
To: broker@example.com
Subject: Re: Larkfield Box
Date: Tue, 12 Jan 2027 09:30:00 +0100
Message-ID: <abc123@example.com>
Content-Type: text/plain; charset=utf-8

What's the churn on the subscription side?

Thanks,
Dana
"""


def test_reads_headers_and_body():
    mail = read_email(PLAIN)
    assert mail.message_id == "<abc123@example.com>"
    assert mail.sender_name == "Dana Whitfield"
    assert mail.sender_address == "dana.whitfield@example.com"  # lowercased
    assert mail.sent_at == datetime(2027, 1, 12, 8, 30, tzinfo=UTC)  # +0100 → UTC
    assert mail.subject == "Re: Larkfield Box"
    assert mail.text == "What's the churn on the subscription side?\n\nThanks,\nDana"
    assert mail.attachments == ()


def test_a_date_without_a_zone_is_read_as_utc():
    raw = PLAIN.replace(b"Tue, 12 Jan 2027 09:30:00 +0100", b"Tue, 12 Jan 2027 09:30:00 -0000")
    assert read_email(raw).sent_at == datetime(2027, 1, 12, 9, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ((b"From: Dana Whitfield <Dana.Whitfield@Example.com>\n", b""), "no sender"),
        ((b"Date: Tue, 12 Jan 2027 09:30:00 +0100\n", b""), "no date"),
        ((b"Tue, 12 Jan 2027 09:30:00 +0100", b"sometime soon"), "can't be read"),
    ],
)
def test_refuses_an_email_without_a_sender_or_a_readable_date(change, message):
    with pytest.raises(CantRead, match=message):
        read_email(PLAIN.replace(*change))


def test_refuses_a_file_over_the_limit():
    with pytest.raises(CantRead, match="2 MB"):
        read_email(PLAIN + b"x" * MAX_BYTES)


def _multipart(html: str, plain: str | None = None, attach: str | None = None) -> bytes:
    mail = EmailMessage()
    mail["From"] = "Sam Okafor <sam@example.com>"
    mail["Date"] = "Wed, 13 Jan 2027 15:00:00 +0000"
    mail["Subject"] = "Numbers"
    if plain is not None:
        mail.set_content(plain)
        mail.add_alternative(html, subtype="html")
    else:
        mail.set_content(html, subtype="html")
    if attach:
        mail.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf", filename=attach)
    return mail.as_bytes()


def test_prefers_the_plain_text_part():
    raw = _multipart("<p>From the <b>HTML</b></p>", plain="From the plain part\n")
    assert read_email(raw).text == "From the plain part"


def test_takes_the_tags_out_of_an_html_only_body():
    raw = _multipart("<div>Can we talk Friday?</div><div>P&amp;L attached<br>Sam</div>")
    assert read_email(raw).text == "Can we talk Friday?\nP&L attached\nSam"


def test_lists_attachment_names():
    raw = _multipart("<p>Here you go</p>", plain="Here you go\n", attach="P&L 2026.pdf")
    mail = read_email(raw)
    assert mail.attachments == ("P&L 2026.pdf",)
    assert mail.text == "Here you go"  # the attachment isn't read as the body


# strip_quoted: what a reply quotes from earlier messages has to go, or it's counted twice.


def test_cuts_at_on_wrote():
    text = (
        "Sounds good, send it over.\n\n"
        "On Tue, 12 Jan 2027 at 09:30, Dana Whitfield <dana@example.com> wrote:\n"
        "> What's the churn?\n"
    )
    assert strip_quoted(text) == "Sounds good, send it over."


def test_cuts_at_on_wrote_wrapped_over_lines():
    text = (
        "Thanks, that helps.\n\n"
        "On Tue, 12 Jan 2027 at 09:30, Dana Whitfield\n"
        "<dana@example.com> wrote:\n\n"
        "What's the churn?\n"
    )
    assert strip_quoted(text) == "Thanks, that helps."


def test_cuts_at_an_original_message_block():
    text = (
        "Will do.\n\n-----Original Message-----\nFrom: Dana\nSent: Tuesday\n\nWhat's the churn?\n"
    )
    assert strip_quoted(text) == "Will do."


def test_cuts_at_a_from_sent_header_block():
    text = (
        "Attached.\n\n"
        "From: Dana Whitfield <dana@example.com>\n"
        "Sent: Tuesday, 12 January 2027 09:30\n"
        "To: broker@example.com\n"
        "Subject: Re: Larkfield Box\n\n"
        "Can you send the P&L?\n"
    )
    assert strip_quoted(text) == "Attached."


def test_keeps_a_from_line_that_starts_no_header_block():
    text = "From: what I can see, the margins are thin.\nAre they?"
    assert strip_quoted(text) == text


def test_drops_lines_quoted_with_a_marker():
    text = "> Can you do 600k?\nYes, 600k works.\n>> older\n"
    assert strip_quoted(text) == "Yes, 600k works."


def test_cuts_at_the_signature():
    text = "Talk Friday.\n-- \nDana Whitfield\nWhitfield Capital\n"
    assert strip_quoted(text) == "Talk Friday."


def test_keeps_on_in_ordinary_sentences():
    text = "On reflection we'll pass.\nThe numbers didn't work for us."
    assert strip_quoted(text) == text


def test_handles_windows_line_endings():
    text = "Yes.\r\n\r\nOn Tue, 12 Jan 2027, Dana wrote:\r\n> Ok?\r\n"
    assert strip_quoted(text) == "Yes."
