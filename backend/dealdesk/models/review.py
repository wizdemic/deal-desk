"""The review queue (SPEC F0.6): imported things Dealdesk won't guess about, waiting for a broker.

Each item says what kind of question it is and carries what's needed to answer it in
`payload_json` (the sender as written, the line numbers, the problems found). Items never
expire. Answering one records who did it, when and what they chose; nothing is deleted.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import str_enum


class ReviewKind(StrEnum):
    UNMATCHED_SENDER = "unmatched_sender"  # who is this? link, create, or not a buyer
    FUTURE_MESSAGES = "future_messages"  # dated after the sim's now: import later, or drop
    UNREADABLE_LINES = "unreadable_lines"  # lines the parser couldn't read: to look at


class ReviewStatus(StrEnum):
    OPEN = "open"
    DONE = "done"  # answered: what was chosen is in resolution_json
    DISMISSED = "dismissed"  # looked at, nothing to do


class ReviewItem(Base):
    __tablename__ = "review_item"
    __table_args__ = (
        CheckConstraint("(status = 'open') = (resolved_at IS NULL)", name="resolved_when_closed"),
        CheckConstraint(
            "(resolved_at IS NULL) = (resolved_by_broker_id IS NULL)", name="resolved_by_someone"
        ),
        # Small index over open items only: the header's count reads it on every page.
        Index("ix_review_item_open", "id", postgresql_where="status = 'open'"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ReviewKind] = mapped_column(str_enum(ReviewKind, "kind"))
    status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus, "status"), default=ReviewStatus.OPEN
    )
    doc_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), index=True)
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deal.id"), index=True)
    payload_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # sim time
    resolved_by_broker_id: Mapped[int | None] = mapped_column(ForeignKey("broker.id"))
    resolution_json: Mapped[dict] = mapped_column(JSONB, default=dict)  # what was chosen
