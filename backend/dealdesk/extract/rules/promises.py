"""Promises (SPEC F0.5): "I'll send the P&L by Friday", from the broker or the buyer.

A broker's promise becomes an open ask on the broker (R1, and R9 when said on a call); a
buyer's becomes a buyer promise (R10). Both keep what was promised and, if said, when by.

Two kinds of phrase:
- **Delivering** something ("I'll send", "I'll share", "I'll get you"): a promise as it stands.
- **Coming back** ("I'll check", "let me ask", "I'll get back to you"): a promise from the
  broker, whose word is the thing being tracked; from a buyer only with a date ("I'll come back
  to you by Friday"), since "I'll let you know" alone promises nothing a broker can chase.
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
KIND = {"broker": ItemKind.BROKER_PROMISE, "buyer": ItemKind.BUYER_PROMISE}


def promises(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    kind = KIND.get(message.role)
    if kind is None:
        return []
    text = message.text
    items, seen = [], set()
    for phrase in find_phrases(text, DELIVERING + COMING_BACK):
        sentence = sentence_of(text, phrase)
        if sentence.start in seen or sentence.text.rstrip().endswith("?"):
            continue
        when = find_date(text, message.sent_at, within=sentence)
        delivering = " ".join(phrase.text.lower().replace("’", "'").split()) in DELIVERING
        if not delivering and message.role == "buyer" and when is None:
            continue
        seen.add(sentence.start)
        what_ends = when[0].start if when and when[0].start > phrase.end else sentence.end
        what = text[phrase.end : what_ends].strip(" ,.;:!-")
        what = re.sub(r"(?:^|\s+)(?:by|before|on|until)$", "", what, flags=re.IGNORECASE)
        payload = {"what": what, "due": when[1].isoformat() if when else None}
        items.append(propose(kind, payload, sentence.text, message))
    return items
