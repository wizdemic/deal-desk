"""The scripted simulation: changes to the world waiting for the sim clock to reach them."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import str_enum


class TimelineKind(StrEnum):
    EVENT = "event"
    CAMPAIGN_START = "campaign_start"
    CAMPAIGN_END = "campaign_end"
    CHECKLIST_UPDATE = "checklist_update"
    STAGE_CHANGE = "stage_change"


class SimTimelineItem(Base):
    """One scripted change, applied when the clock moves past `release_at`.

    For events, the payload holds `occurred_at`, which can be earlier than `release_at`:
    that is how the seed simulates data arriving late.
    """

    __tablename__ = "sim_timeline_item"
    __table_args__ = (
        CheckConstraint(
            "released_at IS NULL OR released_at >= release_at", name="released_after_due"
        ),
        # Advancing asks "which unreleased items are due?"; this index covers only those.
        Index(
            "ix_sim_timeline_item_pending",
            "release_at",
            "id",
            postgresql_where="released_at IS NULL",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    release_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    kind: Mapped[TimelineKind] = mapped_column(str_enum(TimelineKind, "kind"))
    payload_json: Mapped[dict] = mapped_column(JSONB)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # sim time
