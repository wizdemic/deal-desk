"""Passes (SPEC F0.5): a buyer stepping back from a deal, and why.

A pass needs a clear pass phrase ("we'll pass", "not for us", "going to step back"). "Pass"
on its own isn't one ("can you pass this to the seller?"), and neither is "I'll pass it on" or
"I'll pass this to my partner".

The reason comes from keyword scoring against the pass-reason taxonomy, over the whole message
minus the pass phrase itself: each reason's words found count one point each. A clear winner
is the reason. A tie, or no reason words at all, gives `other`, for review: the broker picks
the reason, and the pass still counts.
"""

from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import find_phrases, sentence_of
from dealdesk.models.events import PassReason

PASS_PHRASES = (
    "we'll pass",
    "we will pass",
    "i'll pass",
    "i will pass",
    "going to pass",
    "gonna pass",
    "have to pass",
    "pass on this",
    "pass on this one",
    "pass for now",
    "not for us",
    "not for me",
    "going to step back",
    "we'll step back",
    "i'll step back",
    "we're stepping back",
    "i'm stepping back",
    "step back from this",
    "bow out",
    "bowing out",
    "going to walk away",
    "we'll walk away from this",
    "we're walking away",
    "i'm walking away",
    "not a fit for us",
    "not the right fit",
    "not moving forward",
    "won't be moving forward",
    "not going to proceed",
    "won't be proceeding",
    "decided not to proceed",
    "not the right time for us",
    "not the right time for me",
    "no longer interested",
    "not interested anymore",
    "not interested any more",
)
# "pass" phrases that hand something on instead: "I'll pass it on", "I'll pass this to my partner".
NOT_A_PASS = (
    "pass it on", "pass that on", "pass this on", "pass it along", "pass that along",
    "pass it to", "pass this to", "pass that to", "pass them to", "pass these to",
)  # fmt: skip

REASON_WORDS: dict[PassReason, tuple[str, ...]] = {
    PassReason.VALUATION: (
        "price", "pricey", "expensive", "valuation", "multiple", "overpriced", "too high",
        "asking", "overvalued",
    ),
    PassReason.FINANCIALS_UNVERIFIED: (
        "numbers", "financials", "p&l", "verify", "verified", "unverified", "books", "accounts",
        "can't confirm", "reconcile", "bank statements",
    ),
    PassReason.CUSTOMER_CONCENTRATION: (
        "concentration", "one customer", "one client", "single customer", "single client",
        "biggest client", "biggest customer", "top customer", "top client",
        "too much of the revenue", "too much revenue", "most of the revenue", "two customers",
        "two clients", "two accounts", "few customers", "few clients", "few accounts",
        "wholesale accounts", "key accounts",
    ),
    PassReason.SUPPLIER_DEPENDENCE: (
        "supplier", "suppliers", "manufacturer", "single source", "vendor",
    ),
    PassReason.OWNER_DEPENDENCE: (
        "owner", "founder", "key person", "relationships", "owner hours", "depends on him",
        "depends on her", "depends on them",
    ),
    PassReason.DECLINING_TREND: (
        "declining", "decline", "dropping", "falling", "shrinking", "downtrend", "trending down",
        "down year",
    ),
    PassReason.MODEL_OR_NICHE_FIT: (
        "niche", "model", "outside our", "not our space", "thesis", "our focus", "our lane",
    ),
    PassReason.DEAL_SIZE: (
        "too small", "too big", "too large", "size", "out of our range", "larger deals",
        "smaller deals", "budget",
    ),
    PassReason.TIMING: (
        "timing", "right now", "this quarter", "this year", "another deal", "bandwidth",
        "not the right time", "another acquisition",
    ),
}  # fmt: skip


def passes(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    if message.role != "buyer":
        return []
    text = message.text
    said = [
        f
        for f in find_phrases(text, PASS_PHRASES)
        if not find_phrases(text[f.start : f.end + 12], NOT_A_PASS)
    ]
    if not said:
        return []
    phrase = said[0]
    rest = text[: phrase.start] + " " + text[phrase.end :]
    scores = {
        reason: len(find_phrases(rest, words))
        for reason, words in REASON_WORDS.items()
        if find_phrases(rest, words)
    }
    best = max(scores.values(), default=0)
    winners = [reason for reason, score in scores.items() if score == best]
    reason = winners[0] if len(winners) == 1 else PassReason.OTHER
    payload = {"reason": reason.value, "score": best if reason is not PassReason.OTHER else 0}
    sentence = sentence_of(text, phrase).text
    return [
        propose(ItemKind.PASS, payload, sentence, message, needs_review=reason is PassReason.OTHER)
    ]
