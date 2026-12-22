"""Diligence questions (SPEC F0.5): a buyer asking about something a buyer checks.

A question needs two things in one sentence: it's asked (a "?", or it opens with "can you
share", "what's" and the like) and it names a diligence topic ("churn", "ad spend"). One item
per such sentence, its topic the first named; any others go in `topics`. A broker's questions
aren't diligence questions, and neither is "Thanks!" or "How was your weekend?".
"""

from dealdesk.extract.items import DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import find_phrases, sentence_of

# Topic -> the words that name it. The topic is what the broker sees: "Question: churn".
TOPICS: dict[str, tuple[str, ...]] = {
    "churn": ("churn", "retention", "cancellations", "cancellation rate"),
    "revenue": ("mrr", "arr", "revenue", "sales", "turnover"),
    "profit": ("profit", "margin", "margins", "ebitda", "sde", "net income", "cogs"),
    "financials": ("p&l", "profit and loss", "financials", "bank statements", "tax returns"),
    "cac": ("cac", "acquisition cost", "cost per acquisition", "cpa"),
    "ltv": ("ltv", "lifetime value"),
    "ad spend": ("ad spend", "ads spend", "advertising", "ppc", "roas"),
    "traffic": ("traffic", "visitors", "pageviews", "page views", "sessions"),
    "seo": ("seo", "rankings", "backlinks", "organic traffic"),
    "conversion": ("conversion", "conversion rate", "conversions"),
    "inventory": ("inventory", "stock", "sku", "skus"),
    "supplier": (
        "supplier",
        "suppliers",
        "supplies",
        "supplied",
        "sourcing",
        "manufacturer",
        "manufacturers",
        "vendor",
    ),
    "refunds": ("refund", "refunds", "returns", "chargebacks", "chargeback"),
    "customers": ("customers", "customer", "clients", "client", "concentration"),
    "owner hours": ("owner hours", "hours a week", "hours per week", "time commitment"),
    "staff": ("staff", "employees", "team", "contractors", "va", "freelancers"),
    "growth": ("growth", "trend", "seasonality", "seasonal"),
    "tech": ("tech stack", "hosting", "codebase", "plugins"),
    "contracts": ("contracts", "contract", "lease", "agreements"),
    "legal": ("trademark", "trademarks", "lawsuit", "legal", "ip"),
}
_TOPIC_OF = {word: topic for topic, words in TOPICS.items() for word in words}

# How a question opens when it has no "?": "Can you share the churn numbers."
ASKING = (
    "can you",
    "could you",
    "would you",
    "can i see",
    "could i see",
    "can i get",
    "please share",
    "please send",
    "what is",
    "what's",
    "what are",
    "how much",
    "how many",
    "how is",
    "how are",
    "do you have",
    "is there",
    "are there",
    "i'd like to see",
    "i would like to see",
    "i'd like to understand",
    "i would like to understand",
    "i'd like to know",
    "i would like to know",
    "i'd love to understand",
    "i'd love to know",
    "i'm keen to understand",
    "help me understand",
)


def diligence_questions(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    if message.role != "buyer":
        return []
    text = message.text
    items, seen = [], set()
    for word in find_phrases(text, tuple(_TOPIC_OF)):
        sentence = sentence_of(text, word)
        if sentence.start in seen or not _asked(sentence.text):
            continue
        seen.add(sentence.start)
        named = [f.text.lower() for f in find_phrases(sentence.text, tuple(_TOPIC_OF))]
        topics = list(dict.fromkeys(_TOPIC_OF[w] for w in named))  # in order, once each
        items.append(
            propose(
                ItemKind.DILIGENCE_QUESTION,
                {"topic": topics[0], "topics": topics},
                sentence.text,
                message,
            )
        )
    return items


def _asked(sentence: str) -> bool:
    if sentence.rstrip().endswith("?"):
        return True
    opening = find_phrases(sentence, ASKING)
    return bool(opening) and opening[0].start == 0
