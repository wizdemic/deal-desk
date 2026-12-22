"""Imports and the event log: source documents, messages, extraction runs and events (SPEC F0.4,
§8)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import str_enum


class DocumentKind(StrEnum):
    EMAIL = "email"
    CHAT = "chat"
    TRANSCRIPT = "transcript"
    CSV = "csv"


class ExtractionStatus(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"


class Channel(StrEnum):
    PLATFORM = "platform"
    EMAIL = "email"
    WHATSAPP = "whatsapp"
    PHONE = "phone"
    LINKEDIN = "linkedin"
    OTHER = "other"


class Direction(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class EventType(StrEnum):
    NDA_SIGNED = "nda_signed"
    MESSAGE = "message"
    CALL = "call"
    MEETING = "meeting"
    DILIGENCE_QUESTION = "diligence_question"
    CALL_REQUESTED = "call_requested"
    OFFER = "offer"
    PASS = "pass"
    OPEN_ASK_ON_BROKER = "open_ask_on_broker"
    NOTE = "note"
    CORRECTION = "correction"


class PassReason(StrEnum):
    VALUATION = "valuation"
    FINANCIALS_UNVERIFIED = "financials_unverified"
    CUSTOMER_CONCENTRATION = "customer_concentration"
    SUPPLIER_DEPENDENCE = "supplier_dependence"
    OWNER_DEPENDENCE = "owner_dependence"
    DECLINING_TREND = "declining_trend"
    MODEL_OR_NICHE_FIT = "model_or_niche_fit"
    DEAL_SIZE = "deal_size"
    TIMING = "timing"
    OTHER = "other"


class SourceSystem(StrEnum):
    SEED = "seed"
    PLATFORM = "platform"
    EMAIL = "email"
    CHAT_EXPORT = "chat_export"
    TRANSCRIPT = "transcript"
    CSV = "csv"


class SourceDocument(Base):
    """An uploaded file, kept byte for byte (principle 6: nothing is lost)."""

    __tablename__ = "source_document"
    __table_args__ = (
        CheckConstraint("kind = 'csv' OR deal_id IS NOT NULL", name="messages_need_deal"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[DocumentKind] = mapped_column(str_enum(DocumentKind, "kind"))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)  # re-upload = no-op
    raw: Mapped[bytes] = mapped_column(LargeBinary)
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deal.id"), index=True)
    uploaded_by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time


class Extraction(Base):
    """One extractor run over one document. A newer extractor version adds a new row."""

    __tablename__ = "extraction"
    __table_args__ = (UniqueConstraint("doc_id", "extractor_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("source_document.id"))
    extractor: Mapped[str] = mapped_column(String(32))  # "rules" | "llm"
    extractor_version: Mapped[str] = mapped_column(String(64))  # e.g. "rules_extractor.v2"
    status: Mapped[ExtractionStatus] = mapped_column(str_enum(ExtractionStatus, "status"))
    items_json: Mapped[list[dict]] = mapped_column(JSONB, default=list)  # ProposedItems
    latency_ms: Mapped[int | None] = mapped_column()
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time


class Message(Base):
    """One message read from an import, kept as written (SPEC F0.4): a chat line for now.

    Every message in a file is stored, matched or not, so nothing is lost (principle 6). A
    message becomes an event once its chat's buyer is known; until then `event_id` is empty.
    The same message in a later, overlapping export has the same source id and isn't stored
    again.
    """

    __tablename__ = "message"
    __table_args__ = (UniqueConstraint("source_system", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("source_document.id"), index=True)
    line_ref: Mapped[str] = mapped_column(String(32))  # where in the file: "line 12"
    sender_label: Mapped[str] = mapped_column(String(255))  # as written: a name or a number
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    text: Mapped[str] = mapped_column(Text)
    attachment: Mapped[str | None] = mapped_column(String(255))  # file name; "" if left out
    source_system: Mapped[SourceSystem] = mapped_column(str_enum(SourceSystem, "source_system"))
    external_id: Mapped[str] = mapped_column(String(255))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("event.id"), unique=True)


class Event(Base):
    """The append-only log everything else is derived from. Fix mistakes with a correction event."""

    __tablename__ = "event"
    __table_args__ = (
        UniqueConstraint("source_system", "external_id"),
        CheckConstraint("occurred_at <= ingested_at", name="not_in_future"),
        CheckConstraint(
            "(source_system IS NULL) = (external_id IS NULL)", name="source_id_together"
        ),
        CheckConstraint("(type = 'pass') = (pass_reason IS NOT NULL)", name="pass_has_reason"),
        CheckConstraint(
            "(type = 'correction') = (corrects_event_id IS NOT NULL)", name="correction_has_target"
        ),
        Index("ix_event_deal_id_occurred_at", "deal_id", "occurred_at"),
        Index("ix_event_buyer_id_occurred_at", "buyer_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time it happened
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time it arrived
    broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))  # who logged or took part
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deal.id"))
    buyer_id: Mapped[int | None] = mapped_column(ForeignKey("buyer.id"))
    type: Mapped[EventType] = mapped_column(str_enum(EventType, "type"))
    channel: Mapped[Channel | None] = mapped_column(str_enum(Channel, "channel"))
    direction: Mapped[Direction | None] = mapped_column(str_enum(Direction, "direction"))
    payload_json: Mapped[dict] = mapped_column(JSONB, default=dict)  # topic, amount, date...
    note: Mapped[str | None] = mapped_column(Text)
    pass_reason: Mapped[PassReason | None] = mapped_column(str_enum(PassReason, "pass_reason"))
    source_ref: Mapped[str | None] = mapped_column(String(200))  # line number or mm:ss
    source_system: Mapped[SourceSystem | None] = mapped_column(
        str_enum(SourceSystem, "source_system")
    )
    external_id: Mapped[str | None] = mapped_column(String(255))
    extraction_id: Mapped[int | None] = mapped_column(ForeignKey("extraction.id"))
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaign.id"), index=True)
    corrects_event_id: Mapped[int | None] = mapped_column(ForeignKey("event.id"))
