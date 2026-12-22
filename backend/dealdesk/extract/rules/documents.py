"""Documents (SPEC F0.5): an attachment whose name matches one of the deal's checklist items.

"P&L 2026.pdf" from the seller proposes the P&L as received; from the broker to a buyer it
proposes the P&L as sent (which keeps a broker promise to send it, later). The name is matched
on whole words against each item's label and other names, so "cohorts.csv" finds "MRR, churn
and cohort export" and "p&l_2026.pdf" finds the P&L. Two items matching is a guess, so the
first goes to review. Media left out of an export (no file name) and buyers' attachments
(proof of funds, say) are left alone here.
"""

import re

from dealdesk.extract.items import ChecklistRef, DealContext, InputMessage, ItemKind, ProposedItem
from dealdesk.extract.rules.common import propose
from dealdesk.extract.text import find_phrases

# Other names for the seeded checklist items, by key. A deal can add its own (ChecklistRef).
ALIASES: dict[str, tuple[str, ...]] = {
    "pnl_24m": ("p&l", "pnl", "p and l", "profit and loss", "income statement", "financials"),
    "inventory_report": ("inventory", "stock report"),
    "supplier_list": ("supplier", "suppliers", "supplier list"),
    "payout_reports": ("payout", "payouts", "payout report"),
    "returns_rate": ("returns",),
    "mrr_churn_cohorts": ("cohort", "cohorts", "churn", "mrr"),
    "tech_stack": ("tech stack", "hosting", "stack"),
    "customer_concentration": ("customer concentration", "top customers"),
    "traffic_sources": ("traffic", "traffic sources"),
    "revenue_by_network": ("revenue by network", "affiliate revenue", "ad network"),
    "content_cost": ("content cost", "content costs", "writer costs"),
    "client_contracts": ("contracts", "client list"),
    "client_concentration": ("client concentration", "top clients"),
    "staff_list": ("staff", "contractors", "staff list"),
    "owner_hours": ("owner hours", "time log"),
}
DIRECTION = {"seller": "received", "broker": "sent"}


def documents(message: InputMessage, ctx: DealContext) -> list[ProposedItem]:
    direction = DIRECTION.get(message.role)
    if direction is None or not message.attachment or not ctx.checklist:
        return []
    name = message.attachment
    readable = re.sub(r"[_\-.]+", " ", name)  # "p&l_2026-q4.pdf" -> "p&l 2026 q4 pdf"
    matches = [ref for ref in ctx.checklist if find_phrases(readable, _names(ref))]
    if not matches:
        return []
    ref = matches[0]
    payload = {"item": ref.key, "label": ref.label, "direction": direction}
    return [propose(ItemKind.DOCUMENT, payload, name, message, needs_review=len(matches) > 1)]


def _names(ref: ChecklistRef) -> tuple[str, ...]:
    return (ref.label, *ALIASES.get(ref.key, ()), *ref.aliases)
