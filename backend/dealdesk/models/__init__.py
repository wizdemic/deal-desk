"""Import every model so Base.metadata knows all tables (Alembic reads it)."""

from dealdesk.models.buyer import Buyer, BuyerIdentity, Fact, MergeRecord
from dealdesk.models.core import Broker, Deal, DealStageChange, SimClock
from dealdesk.models.seller import ChecklistItem, ChecklistTemplate, Seller, SellerBlocker

__all__ = [
    "Broker",
    "Buyer",
    "BuyerIdentity",
    "ChecklistItem",
    "ChecklistTemplate",
    "Deal",
    "DealStageChange",
    "Fact",
    "MergeRecord",
    "Seller",
    "SellerBlocker",
    "SimClock",
]
