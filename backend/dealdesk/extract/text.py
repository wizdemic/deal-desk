"""Text helpers the rule detectors share: whole-word phrases, nearness, and money.

Rules are only as precise as their matching. "pass" must not match "password", "LOI" must not
match "loiter", and "$400k" must be read as 400,000 whether it's written "$400k", "400,000",
"0.4M" or "four hundred grand". Every match keeps its position, so the detector can quote the
exact text (SPEC F0.5) and look at the words around it.
"""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import cache


@dataclass(frozen=True)
class Found:
    start: int
    end: int
    text: str  # exactly as written


@dataclass(frozen=True)
class Money(Found):
    amount: int  # whole dollars
    currency_marked: bool  # "$", "USD", "dollars" or "grand": surely money, not a count


def find_phrases(text: str, phrases: tuple[str, ...]) -> list[Found]:
    """Each place one of `phrases` appears as whole words, case aside, in reading order.

    A space in a phrase matches any run of spaces or a line break ("letter of  intent"), and an
    apostrophe matches the curly one phones type ("we’ll pass"). When two phrases overlap
    ("call", "a call"), the longer one wins.
    """
    regex = _phrase_regex(tuple(sorted(phrases, key=len, reverse=True)))
    return [Found(m.start(), m.end(), m.group()) for m in regex.finditer(text)]


@cache
def _phrase_regex(phrases: tuple[str, ...]) -> re.Pattern[str]:
    alternatives = "|".join(
        r"\s+".join(re.escape(word).replace("'", "['’]") for word in p.split())
        for p in phrases
        if p.strip()
    )
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


def near(text: str, found: Found, phrases: tuple[str, ...], chars: int = 60) -> Found | None:
    """The closest of `phrases` within `chars` characters either side of `found`, or None."""
    lo, hi = max(0, found.start - chars), min(len(text), found.end + chars)
    window = [Found(f.start + lo, f.end + lo, f.text) for f in find_phrases(text[lo:hi], phrases)]
    window = [f for f in window if f.end <= found.start or f.start >= found.end]  # not itself
    if not window:
        return None
    return min(window, key=lambda f: min(abs(f.start - found.end), abs(found.start - f.end)))


def near_in_sentence(
    text: str, found: Found, phrases: tuple[str, ...], chars: int = 60
) -> Found | None:
    """`near`, but only within `found`'s own sentence: in "We have $600k set aside. We'd offer
    $420k", the offer word belongs with $420k, not with the $600k a sentence earlier."""
    sentence = sentence_of(text, found)
    inside = Found(found.start - sentence.start, found.end - sentence.start, found.text)
    word = near(sentence.text, inside, phrases, chars)
    if word is None:
        return None
    return Found(word.start + sentence.start, word.end + sentence.start, word.text)


def sentence_of(text: str, found: Found) -> Found:
    """The sentence `found` is in: from the end of the previous sentence (".", "!" or "?"
    followed by a space, or a line break) to the end of its own, ending mark included."""
    start = 0
    for end in _SENTENCE_END.finditer(text, 0, found.start):
        start = end.end()
    after = _SENTENCE_END.search(text, found.end)
    stop = after.end() if after else len(text)
    while start < stop and text[start].isspace():
        start += 1
    while stop > start and text[stop - 1].isspace():
        stop -= 1
    return Found(start, stop, text[start:stop])


# A sentence ends at ".", "!" or "?" followed by a space or the end, or at a line break. So
# "$1.2m" and "e.g. this" don't end one, but "e.g. this" does mid-way: a rare, harmless cut.
_SENTENCE_END = re.compile(r"[.!?]+(?=\s|$)|\n")


def quote(text: str, *spans: Found) -> str:
    """The text from the first span's start to the last one's end: an item's matched_text."""
    return text[min(s.start for s in spans) : max(s.end for s in spans)]


# --- money -----------------------------------------------------------------------------------

_SCALES = {
    "k": 1_000,
    "thousand": 1_000,
    "grand": 1_000,
    "m": 1_000_000,
    "mm": 1_000_000,
    "mil": 1_000_000,
    "million": 1_000_000,
}

# Digits: "$400k", "400,000", "$1.2m", "0.4M", "USD 250,000", "250k dollars".
_DIGITS = re.compile(
    r"""
    (?<![\w.,$])
    (?P<pre>\$|usd\s?|us\$)?
    (?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)
    (?:\s?(?P<scale>k|thousand|grand|mm|m|mil|million)\b)?
    (?P<post>\s?(?:usd|dollars|bucks)\b)?
    (?![\w%])
    """,
    re.IGNORECASE | re.VERBOSE,
)

_UNITS = {
    "zero": 0, "one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}  # fmt: skip
_NUMBER_WORD = "|".join(sorted(_UNITS, key=len, reverse=True))

# Words: "four hundred grand", "half a million", "two hundred and fifty thousand dollars",
# "a million". A scale word (thousand, grand, million) is required: "four" alone is no money.
_WORDS = re.compile(
    rf"""
    (?<!\w)
    (?P<num>
        half\s+a
        |(?:(?:{_NUMBER_WORD})(?:[\s-]+(?:and\s+)?(?:{_NUMBER_WORD}|hundred))*)
    )
    \s+(?P<scale>thousand|grand|million|mil)\b
    (?P<post>\s+(?:dollars|bucks))?
    """,
    re.IGNORECASE | re.VERBOSE,
)


def find_money(text: str) -> list[Money]:
    """Every amount of money in `text`, in reading order.

    A plain number is money only when it's marked ("$", "USD", "dollars"), scaled ("400k",
    "1.2m", "four hundred grand"), or comma-grouped ("400,000"). So "4x", "2027", "12 months",
    "30%" and "3 deals" are not. An unmarked amount is only a candidate: "call in 10m" reads
    as 10 million and "5k subscribers" as 5,000, so `currency_marked` is False and the detector
    must judge from the words around it whether it's an offer, funds, revenue or no money.
    """
    found: list[Money] = []
    for m in _DIGITS.finditer(text):
        scale = (m.group("scale") or "").lower()
        marked = bool(m.group("pre") or m.group("post")) or scale == "grand"
        grouped = "," in m.group("num")
        if not (marked or scale or grouped):
            continue
        try:
            amount = Decimal(m.group("num").replace(",", "")) * _SCALES.get(scale, 1)
        except InvalidOperation:
            continue
        found.append(Money(m.start(), m.end(), m.group().strip(), int(amount), marked))
    for m in _WORDS.finditer(text):
        amount = _words_value(m.group("num")) * _SCALES[m.group("scale").lower()]
        if amount > 0:
            marked = bool(m.group("post")) or m.group("scale").lower() == "grand"
            found.append(Money(m.start(), m.end(), m.group(), int(amount), marked))
    return sorted(found, key=lambda money: money.start)


def _words_value(words: str) -> Decimal:
    """ "four hundred" -> 400, "two hundred and fifty" -> 250, "half a" -> 0.5"""
    if re.fullmatch(r"half\s+a", words.strip(), re.IGNORECASE):
        return Decimal("0.5")
    total = 0
    for word in re.split(r"[\s-]+", words.lower()):
        if word == "and":
            continue
        if word == "hundred":
            total = (total or 1) * 100
        else:
            total += _UNITS[word]
    return Decimal(total)
