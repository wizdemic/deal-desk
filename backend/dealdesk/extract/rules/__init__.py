"""The rule extractor (SPEC F0.5): plain functions over each message, no model, no guessing.

Each detector reads one message and proposes what it surely says, quoting the exact words.
They aim for precision over recall: a question it misses, the broker logs by hand; a question
it makes up costs the broker's trust. The golden scenarios and the evaluation harness (§9) hold
them to that.

The version is stored with everything they propose. Change what a detector finds (a keyword,
a threshold) and the version goes up, so old proposals stay explained by the rules that made
them.
"""

from collections.abc import Callable

from dealdesk.extract.items import DealContext, InputMessage, ProposedItem, quote_check
from dealdesk.extract.rules.acquisitions import past_acquisitions
from dealdesk.extract.rules.calls import call_requests
from dealdesk.extract.rules.channels import reply_channel_requests
from dealdesk.extract.rules.common import VERSION
from dealdesk.extract.rules.documents import documents
from dealdesk.extract.rules.money import funds, offers
from dealdesk.extract.rules.passes import passes
from dealdesk.extract.rules.promises import promises
from dealdesk.extract.rules.questions import diligence_questions

# A detector: one message (and what's known about the deal) in, its proposals out.
Detector = Callable[[InputMessage, DealContext], list[ProposedItem]]

DETECTORS: tuple[Detector, ...] = (
    diligence_questions,
    call_requests,
    offers,
    passes,
    promises,
    funds,
    past_acquisitions,
    reply_channel_requests,
    documents,
)


class RuleExtractor:
    name = "rules"
    version = VERSION

    def __init__(self, detectors: tuple[Detector, ...] = DETECTORS) -> None:
        self.detectors = detectors

    def extract(self, messages: list[InputMessage], ctx: DealContext) -> list[ProposedItem]:
        """Every detector over every message, in message order, then the quote check."""
        items = [
            item
            for message in messages
            for detect in self.detectors
            for item in detect(message, ctx)
        ]
        return quote_check(items, messages)
