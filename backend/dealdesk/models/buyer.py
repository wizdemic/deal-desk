"""Buyer tables: buyers, their identities across channels, merges and facts (SPEC F0.7, F3)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import str_enum


class IdentityKind(StrEnum):
    PLATFORM = "platform"
    EMAIL = "email"
    PHONE = "phone"
    CHAT = "chat"
    LINKEDIN = "linkedin"
    NAME = "name"


class FactKind(StrEnum):
    FUNDS = "funds"
    FINANCING = "financing"
    PAST_ACQUISITION = "past_acquisition"


class FactStatus(StrEnum):
    CLAIMED = "claimed"
    VERIFIED = "verified"
    REJECTED = "rejected"


class VerifiedHow(StrEnum):
    DOCUMENT = "document"
    CALL = "call"
    THIRD_PARTY = "third_party"


class Buyer(Base):
    __tablename__ = "buyer"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    company: Mapped[str | None] = mapped_column(String(200))
    buybox_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    # Set when this buyer was merged into another; the row is kept so a merge can be undone.
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("buyer.id"))


class BuyerIdentity(Base):
    """One way to recognise a buyer: an email, phone number, chat name, platform account..."""

    __tablename__ = "buyer_identity"
    __table_args__ = (
        UniqueConstraint("buyer_id", "kind", "value_normalised"),
        # Not unique: two buyer records sharing an email is how duplicates get spotted.
        Index("ix_buyer_identity_kind_value", "kind", "value_normalised"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("buyer.id"))
    kind: Mapped[IdentityKind] = mapped_column(str_enum(IdentityKind, "kind"))
    value_normalised: Mapped[str] = mapped_column(String(254))


class MergeRecord(Base):
    """A confirmed merge of two buyers, with enough saved to undo it (SPEC F0.7)."""

    __tablename__ = "merge_record"
    __table_args__ = (
        CheckConstraint("survivor_id != merged_id", name="different_buyers"),
        CheckConstraint("undone_at IS NULL OR undone_at >= at", name="undone_after_merge"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    survivor_id: Mapped[int] = mapped_column(ForeignKey("buyer.id"), index=True)
    merged_id: Mapped[int] = mapped_column(ForeignKey("buyer.id"), index=True)
    snapshot_json: Mapped[dict] = mapped_column(JSONB)  # which rows moved, for unmerge
    by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Fact(Base):
    """Something known about a buyer. Starts 'claimed'; only a broker can mark it 'verified'."""

    __tablename__ = "fact"
    __table_args__ = (
        CheckConstraint(
            "status != 'verified' OR (verified_how IS NOT NULL AND verified_at IS NOT NULL"
            " AND verified_by_broker_id IS NOT NULL)",
            name="verified_has_evidence",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("buyer.id"), index=True)
    kind: Mapped[FactKind] = mapped_column(str_enum(FactKind, "kind"))
    value_json: Mapped[dict] = mapped_column(JSONB)  # e.g. {"amount": 400000, "type": "cash"}
    status: Mapped[FactStatus] = mapped_column(
        str_enum(FactStatus, "status"), default=FactStatus.CLAIMED
    )
    source_ref: Mapped[str | None] = mapped_column(String(200))
    logged_by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    verified_how: Mapped[VerifiedHow | None] = mapped_column(str_enum(VerifiedHow, "verified_how"))
    verified_by_broker_id: Mapped[int | None] = mapped_column(ForeignKey("broker.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
