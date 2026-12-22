"""Seller-side tables: sellers, due-diligence checklists and seller blockers (SPEC F0.8)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import BusinessModel, str_enum


class ChecklistStatus(StrEnum):
    NOT_REQUESTED = "not_requested"
    REQUESTED = "requested"
    RECEIVED = "received"
    VERIFIED = "verified"

    @property
    def rank(self) -> int:
        """Position in the item's life: a higher rank is further along."""
        return list(ChecklistStatus).index(self)

    @property
    def date_field(self) -> str | None:
        """The ChecklistItem column that records when the item reached this status."""
        return None if self is ChecklistStatus.NOT_REQUESTED else f"{self.value}_at"


class BlockerKind(StrEnum):
    FINANCIALS = "financials"
    DOCUMENTS = "documents"
    ACCESS = "access"
    SELLER_RESPONSIVENESS = "seller_responsiveness"
    OTHER = "other"


class Seller(Base):
    __tablename__ = "seller"

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)


class ChecklistTemplate(Base):
    """A versioned list of due-diligence items for one business model."""

    __tablename__ = "checklist_template"
    __table_args__ = (UniqueConstraint("business_model", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_model: Mapped[BusinessModel] = mapped_column(str_enum(BusinessModel, "business_model"))
    version: Mapped[int] = mapped_column()
    items_json: Mapped[list[dict]] = mapped_column(JSONB)  # [{"key": ..., "label": ...}, ...]


class ChecklistItem(Base):
    """One due-diligence item on one deal. Overdue 'requested' items become seller blockers."""

    __tablename__ = "checklist_item"
    __table_args__ = (
        UniqueConstraint("deal_id", "key"),
        CheckConstraint(
            "status != 'requested' OR requested_at IS NOT NULL", name="requested_has_date"
        ),
        CheckConstraint(
            "status != 'received' OR received_at IS NOT NULL", name="received_has_date"
        ),
        CheckConstraint(
            "status != 'verified' OR verified_at IS NOT NULL", name="verified_has_date"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"))
    key: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(200))
    status: Mapped[ChecklistStatus] = mapped_column(
        str_enum(ChecklistStatus, "status"), default=ChecklistStatus.NOT_REQUESTED
    )
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # sim time
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)


class SellerBlocker(Base):
    """A blocker logged by hand (e.g. '#deal blocker:"no 2024 P&L"')."""

    __tablename__ = "seller_blocker"
    __table_args__ = (
        CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= opened_at", name="resolved_after_opened"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    kind: Mapped[BlockerKind] = mapped_column(
        str_enum(BlockerKind, "kind"), default=BlockerKind.OTHER
    )
    description: Mapped[str] = mapped_column(Text)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_ref: Mapped[str | None] = mapped_column(String(200))
    logged_by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))


class SellerRequest(Base):
    """A buyer is waiting on something from the seller: a checklist item or a blocker.

    One row per buyer and thing, so three buyers waiting on the P&L are three rows, each with
    when it was asked. Rows are never edited: once the item arrives or the blocker is resolved,
    the request is simply met.
    """

    __tablename__ = "seller_request"
    __table_args__ = (
        CheckConstraint(
            "(checklist_item_id IS NULL) != (seller_blocker_id IS NULL)", name="one_target"
        ),
        UniqueConstraint("checklist_item_id", "buyer_id"),  # nulls never clash
        UniqueConstraint("seller_blocker_id", "buyer_id"),
        Index("ix_seller_request_buyer_id", "buyer_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("buyer.id"))
    checklist_item_id: Mapped[int | None] = mapped_column(ForeignKey("checklist_item.id"))
    seller_blocker_id: Mapped[int | None] = mapped_column(ForeignKey("seller_blocker.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    logged_by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))
