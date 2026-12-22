"""Due dates and meeting dates in messages: "by Friday", "end of week", "on the 15th".

Every date is read relative to when the message was sent, never the real clock, so the same
message always gives the same date, and simulated weeks work. Only a calendar date is kept:
"Thursday morning" is due Thursday.

Our own patterns find the phrase, so a stray word ("may", "second") is never taken for a date,
and handle the idioms people use for deadlines that `dateparser` doesn't read: "end of week",
"EOD", "end of the month", "the weekend", "early next week". `dateparser` reads the rest:
weekdays, "tomorrow", "15 Jan", "20/01", "the 15th", "in two days".
"""

import re
from datetime import date, datetime, timedelta

import dateparser

from dealdesk.extract.text import Found

_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_SHORT_DAYS = "mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun"
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
_MONTH_WORDS = rf"(?:{_MONTHS})[a-z]*\.?"
_COUNT = r"\d+|a|one|two|three|four|five|six|seven|a\s+couple\s+of|a\s+few"

_PHRASE = re.compile(
    rf"""(?<!\w)(?:
        end\s+of\s+(?:the\s+)?(?:day|week|month)|eod|eow|eom|cob|close\s+of\s+business
        |(?:early|mid|late)\s+next\s+week|(?:this|next)\s+(?:week|month)
        |(?:this|the)\s+weekend
        |today|tonight|tomorrow|this\s+(?:morning|afternoon|evening)
        |(?:(?:this|next|on)\s+)?(?:{_DAYS}|{_SHORT_DAYS})(?:\s+(?:morning|afternoon|evening))?
        |in\s+(?:{_COUNT})\s+(?:days?|weeks?)
        |(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)(?:\s+of\s+{_MONTH_WORDS})?
        |\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_WORDS}
        |{_MONTH_WORDS}\s+\d{{1,2}}(?:st|nd|rd|th)?
        |\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?
    )(?!\w)""",
    re.IGNORECASE | re.VERBOSE,
)

# "may" and "sun" are words as often as dates: only as part of a longer date ("May 3").
_TOO_AMBIGUOUS = {"may", "sun", "sat", "wed", "mar"}


def find_date(
    text: str, sent_at: datetime, within: Found | None = None
) -> tuple[Found, date] | None:
    """The first date phrase in `text` (or only inside `within`), and the date it means."""
    start, end = (within.start, within.end) if within else (0, len(text))
    for m in _PHRASE.finditer(text, start, end):
        if m.group().lower() in _TOO_AMBIGUOUS:
            continue
        when = read_date(m.group(), sent_at)
        if when is not None:
            return Found(m.start(), m.end(), m.group()), when
    return None


def read_date(phrase: str, sent_at: datetime) -> date | None:
    """What a date phrase means for a message sent at `sent_at`. None if it can't be read."""
    day = sent_at.date()
    said = " ".join(phrase.lower().split())
    friday = day + timedelta(days=(4 - day.weekday()) % 7)  # this week's (or today, a Friday)
    idioms = {
        "end of day": day,
        "end of the day": day,
        "eod": day,
        "cob": day,
        "close of business": day,
        "end of week": friday,
        "end of the week": friday,
        "eow": friday,
        "this week": friday,
        "the weekend": day + timedelta(days=(5 - day.weekday()) % 7),
        "this weekend": day + timedelta(days=(5 - day.weekday()) % 7),
        "next week": friday + timedelta(days=7),
        "early next week": friday + timedelta(days=3),  # Monday
        "mid next week": friday + timedelta(days=5),  # Wednesday
        "late next week": friday + timedelta(days=7),
        "end of month": _month_end(day),
        "end of the month": _month_end(day),
        "eom": _month_end(day),
    }
    if said in idioms:
        return idioms[said]
    said = re.sub(r"^on\s+", "", said)
    said = re.sub(r"\b(a\s+couple\s+of|a\s+few)\b", "2", said)  # "in a couple of days"
    parsed = dateparser.parse(
        said,
        languages=["en"],
        settings={
            "RELATIVE_BASE": sent_at.replace(tzinfo=None),
            "PREFER_DATES_FROM": "future",
            "DATE_ORDER": "DMY",
            "RETURN_AS_TIMEZONE_AWARE": False,
        },
    )
    return parsed.date() if parsed else None


def _month_end(day: date) -> date:
    first_of_next = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    return first_of_next - timedelta(days=1)
