"""Past acquisitions (SPEC F0.5): a buyer saying they've bought businesses before.

It matters for qualification (F3), and it's easy to overstate, so it's always a claim and
always goes to review: the broker confirms it before it counts. The phrases need "I" or "we"
doing the buying, so "customers acquired" and "bought from us" don't count.
"""

from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import find_phrases, sentence_of

PHRASES = (
    "i've bought",
    "i have bought",
    "we've bought",
    "we have bought",
    "i've acquired",
    "i have acquired",
    "we've acquired",
    "we have acquired",
    "i acquired",
    "we acquired",
    "my portfolio",
    "our portfolio",
    "previous acquisition",
    "previous acquisitions",
    "past acquisition",
    "past acquisitions",
    "bought and sold",
    "i've owned",
    "we've owned",
    "i've exited",
    "we've exited",
)


def past_acquisitions(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    if message.role != "buyer":
        return []
    found = find_phrases(message.text, PHRASES)
    if not found:
        return []
    sentence = sentence_of(message.text, found[0]).text
    return [propose(ItemKind.PAST_ACQUISITION, {}, sentence, message, needs_review=True)]
