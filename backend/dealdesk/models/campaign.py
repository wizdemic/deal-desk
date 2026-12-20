"""Campaign tracker tables: marketing actions per deal and the buyers they reached (SPEC F1)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import str_enum


class CampaignType(StrEnum):
    LISTING_COPY = "listing_copy"
    EMAIL_BLAST = "email_blast"
    EXTERNAL_POST = "external_post"
    DIRECT_OUTREACH = "direct_outreach"


class FunnelMetric(StrEnum):
    NDA_SIGNED = "nda_signed"
    BUYER_INITIATED_CONTACT = "buyer_initiated_contact"
    CALL_HELD = "call_held"
    OFFER = "offer"


class ExpectedDirection(StrEnum):
    INCREASE = "increase"
    DECREASE = "decrease"


class Conclusion(StrEnum):
    SUPPORTED = "supported"
    NOT_SUPPORTED = "not_supported"
    INCONCLUSIVE = "inconclusive"


class TouchKind(StrEnum):
    SENT = "sent"
    CLICKED = "clicked"
    REPLIED = "replied"
    SELF_REPORTED = "self_reported"


class Campaign(Base):
    """One marketing action for one deal, with the hypothesis it tests."""

    __tablename__ = "campaign"
    __table_args__ = (
        CheckConstraint("length(trim(hypothesis)) > 0", name="hypothesis_required"),
        CheckConstraint(
            "type != 'listing_copy' OR copy_json IS NOT NULL", name="listing_copy_has_copy"
        ),
        CheckConstraint(
            "type != 'email_blast' OR segment_json IS NOT NULL", name="email_blast_has_segment"
        ),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ends_after_start"),
        # At most one active listing copy per deal.
        Index(
            "uq_campaign_one_active_listing_copy",
            "deal_id",
            unique=True,
            postgresql_where="type = 'listing_copy' AND ended_at IS NULL",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    type: Mapped[CampaignType] = mapped_column(str_enum(CampaignType, "type"))
    name: Mapped[str] = mapped_column(String(200))
    copy_json: Mapped[dict | None] = mapped_column(JSONB)  # headline, teaser, description
    segment_json: Mapped[dict | None] = mapped_column(JSONB)  # who an email blast targets
    hypothesis: Mapped[str] = mapped_column(Text)
    expected_metric: Mapped[FunnelMetric] = mapped_column(str_enum(FunnelMetric, "expected_metric"))
    expected_direction: Mapped[ExpectedDirection] = mapped_column(
        str_enum(ExpectedDirection, "expected_direction")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    conclusion: Mapped[Conclusion | None] = mapped_column(str_enum(Conclusion, "conclusion"))
    conclusion_note: Mapped[str | None] = mapped_column(Text)
    confounders_json: Mapped[dict] = mapped_column(JSONB, default=dict)  # price changed? ...
    created_by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))


class Touch(Base):
    """A buyer reached by a campaign: sent, clicked, replied, or said that's how they found it."""

    __tablename__ = "touch"
    __table_args__ = (
        UniqueConstraint("campaign_id", "buyer_id", "kind"),
        Index("ix_touch_buyer_id_at", "buyer_id", "at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaign.id"))
    buyer_id: Mapped[int] = mapped_column(ForeignKey("buyer.id"))
    kind: Mapped[TouchKind] = mapped_column(str_enum(TouchKind, "kind"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
