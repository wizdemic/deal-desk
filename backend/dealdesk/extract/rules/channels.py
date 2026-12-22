"""Reply-channel requests (SPEC F0.5, F0.11): a buyer asking to be answered somewhere else.

"Can you email me the P&L at sam@example.com" asks for email; "WhatsApp me on +65 9123 4567"
for WhatsApp; "keep it here" for the platform. The address goes with it when the message gives
one. It's only ever a proposal: the broker confirms before the reply channel changes.
"""

import re

from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import find_phrases, sentence_of
from dealdesk.models.events import Channel

PHRASES: dict[Channel, tuple[str, ...]] = {
    Channel.EMAIL: (
        "email me",
        "e-mail me",
        "my email is",
        "my email address is",
        "send it to my email",
        "send them to my email",
        "to my email",
        "drop me an email",
        "prefer email",
        "email is better",
        "email works better",
        "reply by email",
        "continue on email",
        "continue over email",
        "move to email",
    ),
    Channel.WHATSAPP: (
        "whatsapp me",
        "message me on whatsapp",
        "text me",
        "my whatsapp is",
        "my number is",
        "prefer whatsapp",
        "whatsapp is better",
        "reach me on whatsapp",
        "continue on whatsapp",
        "move to whatsapp",
    ),
    Channel.PLATFORM: (
        "reply here",
        "keep it here",
        "keep it on the platform",
        "reply on the platform",
        "message me here",
    ),
}
_CHANNEL_OF = {phrase: channel for channel, phrases in PHRASES.items() for phrase in phrases}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"\+?\d[\d\s()-]{6,}\d")


def reply_channel_requests(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    if message.role != "buyer":
        return []
    text = message.text
    found = find_phrases(text, tuple(_CHANNEL_OF))
    if not found:
        return []
    phrase = found[0]
    channel = _CHANNEL_OF[" ".join(phrase.text.lower().replace("’", "'").split())]
    address = None
    if channel is Channel.EMAIL and (m := _EMAIL.search(text)):
        address = m.group()
    elif channel is Channel.WHATSAPP and (m := _PHONE.search(text)):
        digits = re.sub(r"\D", "", m.group())
        plus = "+" if m.group().startswith("+") else ""  # the country code, when written
        address = plus + digits if len(digits) >= 7 else None
    payload = {"channel": channel.value, "address": address}
    sentence = sentence_of(text, phrase).text
    return [propose(ItemKind.REPLY_CHANNEL_REQUEST, payload, sentence, message)]
