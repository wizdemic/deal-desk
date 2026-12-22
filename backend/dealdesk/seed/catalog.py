"""Fixed reference material the simulated world is built from. Plain data: no randomness.

Every name here is invented. Business names combine made-up words; people have common first
names and invented surnames. Nothing refers to a real company, person or marketplace.
"""

from dataclasses import dataclass

from dealdesk.models.core import BusinessModel
from dealdesk.models.events import PassReason

# --- people ----------------------------------------------------------------------------------

# The first broker is you; the other two are fictional colleagues.
BROKERS: tuple[tuple[str, str], ...] = (
    ("Nigel", "nigel@dealdesk.test"),
    ("Alex Tan", "alex@dealdesk.test"),
    ("Priya Raman", "priya@dealdesk.test"),
)

BUYER_FIRST_NAMES: tuple[str, ...] = (
    "Daniel",
    "Sam",
    "Mei",
    "Arjun",
    "Hannah",
    "Marcus",
    "Lena",
    "Omar",
    "Grace",
    "Tomas",
    "Aisha",
    "Ben",
    "Chloe",
    "Ravi",
    "Sofia",
    "Wei",
    "Noah",
    "Ines",
    "Kofi",
    "Yuki",
)
BUYER_SURNAMES: tuple[str, ...] = (
    "Ashgrove",
    "Bellwick",
    "Corran",
    "Dunmore",
    "Elvane",
    "Farrow",
    "Galloway",
    "Hartlow",
    "Iverson",
    "Kestrel",
    "Lindqvane",
    "Marlowe",
    "Norcott",
    "Pemberly",
    "Quillan",
    "Rowntree",
)

# --- businesses ------------------------------------------------------------------------------

NAME_PREFIXES: tuple[str, ...] = (
    "Copperleaf",
    "Bluepine",
    "Little Lantern",
    "Kettle & Fern",
    "Quiet Harbour",
    "Brightmoss",
    "Saltgrove",
    "Amberfold",
    "Hollowbrook",
    "Larkspur Lane",
    "Tinwhistle",
    "Mosswick",
)

# (niche, name suffix) pairs per business model.
NICHES: dict[BusinessModel, tuple[tuple[str, str], ...]] = {
    BusinessModel.ECOM: (
        ("pet accessories", "Pet Co."),
        ("home fitness gear", "Fitness"),
        ("eco cleaning supplies", "Home Goods"),
        ("specialty coffee", "Coffee Roasters"),
        ("children's wooden toys", "Toys"),
    ),
    BusinessModel.SAAS: (
        ("appointment scheduling for clinics", "Scheduling"),
        ("invoicing for freelancers", "Invoicing"),
        ("inventory sync for online stores", "Sync"),
        ("employee onboarding", "Onboard"),
        ("review management for restaurants", "Reviews"),
    ),
    BusinessModel.CONTENT: (
        ("personal finance blog", "Money Notes"),
        ("hiking trail guides", "Trails"),
        ("home espresso reviews", "Espresso Guide"),
        ("indoor plant care", "Plant Journal"),
    ),
    BusinessModel.AGENCY: (
        ("paid search agency", "Search Partners"),
        ("SEO agency", "SEO Studio"),
        ("B2B content agency", "Content Studio"),
        ("ecommerce development agency", "Commerce Lab"),
    ),
}

# --- due-diligence checklists (SPEC F0.8) ----------------------------------------------------

# (key, label) per business model. Every model also needs an accountant-prepared P&L, because
# chasing verified financials is the problem the PRD describes.
PNL: tuple[str, str] = ("pnl_24m", "Accountant-prepared P&L (24 months)")

CHECKLISTS: dict[BusinessModel, tuple[tuple[str, str], ...]] = {
    BusinessModel.ECOM: (
        PNL,
        ("inventory_report", "Inventory report"),
        ("supplier_list", "Supplier list and terms"),
        ("payout_reports", "Platform and payment payout reports"),
        ("ad_account_access", "Ad account access"),
        ("returns_rate", "Returns rate"),
    ),
    BusinessModel.SAAS: (
        PNL,
        ("mrr_churn_cohorts", "MRR, churn and cohort export"),
        ("payment_processor_access", "Payment processor access"),
        ("tech_stack", "Tech stack and hosting list"),
        ("customer_concentration", "Customer concentration"),
    ),
    BusinessModel.CONTENT: (
        PNL,
        ("analytics_access", "Analytics access (24 months)"),
        ("traffic_sources", "Traffic sources split"),
        ("revenue_by_network", "Revenue by affiliate and ad network"),
        ("content_cost", "Content production cost"),
    ),
    BusinessModel.AGENCY: (
        PNL,
        ("client_contracts", "Client list and contract terms"),
        ("client_concentration", "Client concentration"),
        ("staff_list", "Staff and contractor list"),
        ("owner_hours", "Owner hours"),
    ),
}

# --- what buyers say -------------------------------------------------------------------------

# Diligence questions by topic. Each contains a question mark and its topic word, so the rule
# extractor in slice 2 can be tested against them (SPEC F0.5).
QUESTIONS: dict[str, tuple[str, ...]] = {
    "churn": (
        "What does monthly churn look like over the last year?",
        "Is churn higher for customers on the monthly plan?",
    ),
    "mrr": ("How has MRR moved over the last 12 months?",),
    "cac": ("What is the blended CAC across your paid channels?",),
    "inventory": (
        "How much inventory is on hand, and how long is the reorder cycle?",
        "Is the inventory included in the asking price?",
    ),
    "supplier": ("Are there backup suppliers if the main one falls through?",),
    "refund": ("What is the refund rate over the last six months?",),
    "traffic": (
        "How much of the traffic is organic versus paid?",
        "Did traffic drop after the last search update?",
    ),
    "margin": ("What are gross margins after shipping and fees?",),
    "owner hours": ("How many owner hours a week does this take today?",),
    "staff": ("Would the staff stay on after a sale?",),
    "ad spend": ("How much ad spend does it take to hold revenue flat?",),
}

CALL_REQUESTS: tuple[str, ...] = (
    "Could we jump on a call this week to go through the numbers?",
    "I'd like to meet the founder before going further. Can we schedule something?",
    "Happy to hop on a video call whenever suits.",
)

# Pass messages by reason. Each uses a pass phrase plus the reason's keywords (SPEC F1, F0.5).
PASSES: dict[PassReason, tuple[str, ...]] = {
    PassReason.VALUATION: (
        "We'll pass for now. The asking price is too high at this multiple.",
        "Not for us at this valuation, sorry.",
    ),
    PassReason.FINANCIALS_UNVERIFIED: (
        "We'll pass until there's an accountant-prepared P&L. The numbers aren't verified.",
    ),
    PassReason.CUSTOMER_CONCENTRATION: (
        "Going to step back. Too much revenue depends on one customer.",
    ),
    PassReason.SUPPLIER_DEPENDENCE: ("Not for us. Relying on a single supplier is too risky.",),
    PassReason.OWNER_DEPENDENCE: (
        "We'll pass. It looks too dependent on the owner to run day to day.",
    ),
    PassReason.DECLINING_TREND: ("Going to step back. Revenue has been declining for a year.",),
    PassReason.MODEL_OR_NICHE_FIT: ("Not for us. This niche doesn't fit what we're building.",),
    PassReason.DEAL_SIZE: ("We'll pass. The deal size is too small for our fund.",),
    PassReason.TIMING: ("Not the right time for us. We're closing another acquisition.",),
}

# What brokers say back. The commitment phrases ("I'll send") are what the rule extractor will
# treat as an open ask on the broker (SPEC F0.5).
BROKER_REPLIES: tuple[str, ...] = (
    "Thanks for the question. I'll send the export over today.",
    "Good question. Let me check with the founder and come back to you.",
    "I'll get you the numbers by end of week.",
)

# --- listing copy for the campaign tracker (SPEC F1) -----------------------------------------


@dataclass(frozen=True)
class CopyChange:
    """A listing headline change, with the hypothesis it tests."""

    before: str
    after: str
    hypothesis: str


COPY_CHANGES: dict[BusinessModel, CopyChange] = {
    BusinessModel.ECOM: CopyChange(
        before="Profitable pet accessories brand for sale",
        after="Pet brand with 38% repeat customers and stable supplier terms",
        hypothesis="Leading with repeat customers will lift buyer-initiated contacts.",
    ),
    BusinessModel.SAAS: CopyChange(
        before="B2B scheduling software for sale",
        after="92% recurring revenue scheduling SaaS, under 3% monthly churn",
        hypothesis="Leading with recurring revenue will lift buyer-initiated contacts "
        "from SaaS operators.",
    ),
    BusinessModel.CONTENT: CopyChange(
        before="Established content site for sale",
        after="Content site with 70% organic traffic across three revenue sources",
        hypothesis="Showing traffic diversity will lift buyer-initiated contacts.",
    ),
    BusinessModel.AGENCY: CopyChange(
        before="Digital agency for sale",
        after="Agency on 12-month retainers, owner works 10 hours a week",
        hypothesis="Showing low owner dependence will lift buyer-initiated contacts.",
    ),
}
