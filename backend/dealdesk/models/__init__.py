"""Import every model so Base.metadata knows all tables (Alembic reads it)."""

from dealdesk.models.core import Broker, Deal, DealStageChange, SimClock

__all__ = ["Broker", "Deal", "DealStageChange", "SimClock"]
