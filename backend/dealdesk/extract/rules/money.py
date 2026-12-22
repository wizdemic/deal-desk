"""Offers and funds (SPEC F0.5): amounts a buyer names, judged by the words around them.

An amount alone says nothing: "$400k" may be an offer, cash in the bank, or the business's
revenue. So each needs its own words close by:
- an **offer**: an offer word ("offer", "LOI", "we'd pay") in the same sentence, within 60
  characters, and no fund word nearer;
- **funds**: a fund word ("cash", "set aside", "proof of funds", "loan") in the same sentence,
  within 60 characters, and no offer word nearer, so "we'll offer $230k cash" is an offer.
The same sentence, because "We have $600k set aside. We'd offer $420k" holds two amounts, each
with its own words.
An amount that describes the business ("$400k ARR", "$5k a month", "profit of $90k") is
neither, whatever is nearby: this is the SPEC's "$400k ARR must not become funds" case.

Only buyers' messages count. Funds are always a claim: only a broker can verify them (F3).
"""

import re

from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import Found, Money, find_money, find_phrases, near_in_sentence, quote

OFFER_WORDS = (
    "offer",
    "offering",
    "offered",
    "loi",
    "letter of intent",
    "bid",
    "we'd pay",
    "we would pay",
    "we will pay",
    "we'll pay",
    "i'd pay",
    "i would pay",
    "i'll pay",
    "we can do",
    "we could do",
    "come in at",
    "would the seller take",
    "would the seller accept",
    "would they take",
    "would they accept",
    "would you take",
    "would you accept",
)
LOI_WORDS = ("loi", "letter of intent")

FUND_WORDS = {
    "cash": ("cash", "liquid", "liquidity", "savings", "set aside", "put aside", "in the bank"),
    "loan": ("loan", "sba", "bank financing", "financing", "finance", "borrow", "lender"),
    "investor": ("investor", "investors", "my fund", "our fund", "partners", "backers", "lp"),
    "proof": ("proof of funds", "pof", "funds", "capital", "war chest", "dry powder"),
}
_FINANCING_OF = {word: kind for kind, words in FUND_WORDS.items() for word in words}
# A fund word ruled out rather than claimed: "no outside financing needed", "without a loan".
_NEGATED = re.compile(
    r"\b(?:no|not|without|don't need|do not need|no need for)\s+(?:\w+\s+){0,2}$",
    re.IGNORECASE,
)

# Words right after an amount that make it a measure of the business, not the buyer's money.
_BUSINESS_MEASURE = re.compile(
    r"""^\s*(?:in\s+|of\s+)?(?:
        arr|mrr|revenue|sales|turnover|profit|profits|ebitda|sde|net|gross|margin|cash\s*flow
        |a\s+month|per\s+month|/\s*mo(?:nth)?|a\s+year|per\s+year|/\s*y(?:ea)?r|annually|monthly
        |listing|asking|valuation|multiple|ad\s+spend|in\s+ads|traffic|visitors|subscribers
    )\b""",
    re.IGNORECASE | re.VERBOSE,
)
# Words just before an amount that do the same: "revenue of $400k", "asking $300k".
_BUSINESS_BEFORE = re.compile(
    r"""(?:arr|mrr|revenue|sales|turnover|profit|ebitda|sde|cash\s*flow|asking
        |listed\s+at|valued\s+at|valuation\s+of|price\s+of|priced\s+at|spend\s+of|spending)
        \s*(?:of|is|was|at|:)?\s*$""",
    re.IGNORECASE | re.VERBOSE,
)


def offers(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    """An amount with an offer word near it. A range ("$250k-$300k") is proposed at its low
    end, for review: the broker should confirm which number the buyer means."""
    if message.role != "buyer":
        return []
    text = message.text
    pairs = []
    for money in _buyer_money(text):
        word = near_in_sentence(text, money, OFFER_WORDS)
        fund = near_in_sentence(text, money, tuple(_FINANCING_OF))
        if word is not None and (fund is None or _distance(word, money) < _distance(fund, money)):
            pairs.append((money, word))
    if not pairs:
        return []
    (first, word), rest = pairs[0], [money for money, _ in pairs[1:]]
    ranged = bool(rest) and rest[0].start - first.end <= 5  # "$250k-$300k", "$250k - 300k"
    shown = [word, first, rest[0]] if ranged else [word, first]
    payload = {"amount": first.amount, "loi": bool(find_phrases(text, LOI_WORDS))}
    return [propose(ItemKind.OFFER, payload, quote(text, *shown), message, needs_review=ranged)]


def funds(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    """Amounts with a fund word nearer than any offer word: a claim about the buyer's money."""
    if message.role != "buyer":
        return []
    text = message.text
    claimed = _without_ruled_out(text)  # "no outside financing" blanked out, same length
    items = []
    for money in _buyer_money(text):
        fund = near_in_sentence(claimed, money, tuple(_FINANCING_OF))
        if fund is None:
            continue
        offer = near_in_sentence(text, money, OFFER_WORDS)
        if offer is not None and _distance(offer, money) <= _distance(fund, money):
            continue  # "we'll offer $230k cash": the amount is the offer
        kinds = {
            _FINANCING_OF[f.text.lower()]
            for f in find_phrases(claimed, tuple(_FINANCING_OF))
            if _FINANCING_OF[f.text.lower()] != "proof"
        }
        financing = kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else None)
        payload = {"amount": money.amount, "financing_type": financing}
        items.append(propose(ItemKind.FUNDS, payload, quote(text, fund, money), message))
    return items


def _buyer_money(text: str) -> list[Money]:
    """Amounts that could be the buyer's: marked or scaled money, not a measure of the
    business ("$400k ARR", "revenue of $1.2m")."""
    return [
        m
        for m in find_money(text)
        if not _BUSINESS_MEASURE.match(text[m.end : m.end + 30])
        and not _BUSINESS_BEFORE.search(text[max(0, m.start - 30) : m.start])
    ]


def _distance(a: Found, b: Found) -> int:
    return min(abs(a.start - b.end), abs(b.start - a.end))


def _without_ruled_out(text: str) -> str:
    """The text with each ruled-out fund word ("no outside financing") replaced by spaces, so
    it's never the nearest fund word or a financing type, and positions stay the same."""
    for word in find_phrases(text, tuple(_FINANCING_OF)):
        if _NEGATED.search(text[max(0, word.start - 40) : word.start]):
            text = text[: word.start] + " " * (word.end - word.start) + text[word.end :]
    return text
