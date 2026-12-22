"""Promises (SPEC F0.5): "I'll send the P&L by Friday", from the broker or the buyer.

A broker's promise becomes an open ask on the broker (R1, and R9 when said on a call); a
buyer's becomes a buyer promise (R10). Both keep what was promised and, if said, when by.

Three kinds of phrase:
- **Delivering** something ("I'll send", "I'll share", "I'll get you"): a promise as it stands.
- **Coming back** ("I'll check", "let me ask", "I'll get back to you"): a promise from the
  broker, whose word is the thing being tracked; from a buyer only with a date ("I'll come back
  to you by Friday"), since "I'll let you know" alone promises nothing a broker can chase.
- **To follow** ("an LOI to follow by end of week"): what's promised comes before the phrase,
  and it counts only with a date, from either side.
A sentence that is a question ("Shall I send it?", "I'll send it over, ok?") isn't a promise.
"""

import re

from dealdesk.extract.dates import find_date
from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import find_phrases, sentence_of

DELIVERING = (
    "i'll send",
    "i will send",
    "we'll send",
    "we will send",
    "i'll share",
    "we'll share",
    "i'll forward",
    "i'll email",
    "i'll get you",
    "i will get you",
    "we'll get you",
    "i'll get the",
    "i'll pull",
    "i'll dig up",
    "i'll put together",
    "i'll prepare",
    "i'll set up",
    "i'll arrange",
    "i'll introduce",
    "i'll intro",
    "will send over",
    "will send you",
    "i'll walk you through",
    "we'll walk you through",
    "i'll take you through",
)
COMING_BACK = (
    "i'll check",
    "i will check",
    "let me check",
    "i'll ask",
    "let me ask",
    "i'll find out",
    "let me find out",
    "i'll confirm",
    "i'll come back to you",
    "i'll get back to you",
    "we'll come back to you",
    "we'll get back to you",
    "i'll revert",
    "i'll follow up",
    "i'll let you know",
    "we'll let you know",
)
# "An LOI to follow by Friday": what's promised comes before the phrase, and only with a date.
FOLLOWING = ("to follow",)
KIND = {"broker": ItemKind.BROKER_PROMISE, "buyer": ItemKind.BUYER_PROMISE}


def promises(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    kind = KIND.get(message.role)
    if kind is None:
        return []
    text = message.text
    items, seen = [], set()
    for phrase in find_phrases(text, DELIVERING + COMING_BACK + FOLLOWING):
        sentence = sentence_of(text, phrase)
        if sentence.start in seen or sentence.text.rstrip().endswith("?"):
            continue
        when = find_date(text, message.sent_at, within=sentence)
        said = " ".join(phrase.text.lower().replace("’", "'").split())
        if said in FOLLOWING:
            if when is None:
                continue
            what = _before(text, sentence.start, phrase.start)
        else:
            if said not in DELIVERING and message.role == "buyer" and when is None:
                continue
            what_ends = when[0].start if when and when[0].start > phrase.end else sentence.end
            what = text[phrase.end : what_ends].strip(" ,.;:!-")
            what = re.sub(r"(?:^|\s+)(?:by|before|on|until)$", "", what, flags=re.IGNORECASE)
        seen.add(sentence.start)
        payload = {"what": what, "due": when[1].isoformat() if when else None}
        items.append(propose(kind, payload, sentence.text, message))
    return items


def _before(text: str, sentence_start: int, phrase_start: int) -> str:
    """What comes before "to follow", back to the last comma: "with an LOI" -> "an LOI"."""
    clause = text[sentence_start:phrase_start].rsplit(",", 1)[-1].strip(" ;:-")
    return re.sub(r"^(?:with|and|plus)\s+", "", clause, flags=re.IGNORECASE)
