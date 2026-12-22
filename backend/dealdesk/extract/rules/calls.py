"""Call requests (SPEC F0.5): a buyer asking to talk, with the date if they give one.

The phrase has to be a request ("jump on a call", "meet the founder", "can we schedule"), so
"as discussed on the call" or "thanks for the call" isn't one. The date is the first date in the
same sentence ("this week", "Thursday"), read from when the message was sent; none is fine.
"""

from dealdesk.extract.dates import find_date
from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import find_phrases, sentence_of

PHRASES = (
    "jump on a call",
    "hop on a call",
    "get on a call",
    "hop on a video call",
    "jump on a video call",
    "a quick call",
    "set up a call",
    "schedule a call",
    "book a call",
    "arrange a call",
    "can we have a call",
    "could we have a call",
    "a video call",
    "can we talk",
    "could we talk",
    "can we speak",
    "could we speak",
    "can we schedule",
    "could we schedule",
    "schedule something",
    "meet the founder",
    "meet the seller",
    "meet the owner",
    "speak with the founder",
    "speak with the seller",
    "speak to the seller",
    "speak to the founder",
    "talk to the seller",
    "talk to the founder",
    "chat with the seller",
    "chat with the founder",
)


def call_requests(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    if message.role != "buyer":
        return []
    found = find_phrases(message.text, PHRASES)
    if not found:
        return []
    sentence = sentence_of(message.text, found[0])
    when = find_date(message.text, message.sent_at, within=sentence)
    payload = {"date": when[1].isoformat() if when else None}
    return [propose(ItemKind.CALL_REQUESTED, payload, sentence.text, message)]
