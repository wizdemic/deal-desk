"""Import every model so Base.metadata knows all tables (Alembic reads it)."""

from dealdesk.models.buyer import Buyer, BuyerIdentity, Fact, MergeRecord
from dealdesk.models.campaign import Campaign, Touch
from dealdesk.models.core import Broker, Deal, DealStageChange, SimClock
from dealdesk.models.events import Event, Extraction, Message, SourceDocument
from dealdesk.models.next_steps import DraftTemplate, NextStep, Qualification
from dealdesk.models.reporting import ConfidencePulse, Digest, Job
from dealdesk.models.review import ReviewItem
from dealdesk.models.seller import (
    ChecklistItem,
    ChecklistTemplate,
    Seller,
    SellerBlocker,
    SellerRequest,
)
from dealdesk.models.simulation import SimTimelineItem

__all__ = [
    "Broker",
    "Buyer",
    "BuyerIdentity",
    "Campaign",
    "ChecklistItem",
    "ChecklistTemplate",
    "ConfidencePulse",
    "Deal",
    "DealStageChange",
    "Digest",
    "DraftTemplate",
    "Event",
    "Extraction",
    "Fact",
    "Job",
    "MergeRecord",
    "Message",
    "NextStep",
    "Qualification",
    "ReviewItem",
    "Seller",
    "SellerBlocker",
    "SellerRequest",
    "SimClock",
    "SimTimelineItem",
    "SourceDocument",
    "Touch",
]
