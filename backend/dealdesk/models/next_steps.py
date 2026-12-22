"""Derived outputs: buyer qualification, suggested next steps and their draft templates (F2, F3)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import str_enum


class Tier(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    UNQUALIFIED = "unqualified"


class RuleId(StrEnum):
    R1 = "R1"  # buyer waiting on a reply
    R2 = "R2"  # tier-A pair untouched for 7 days
    R3 = "R3"  # seller item or blocker overdue
    R4 = "R4"  # funds only claimed
    R5 = "R5"  # repeated pass reason
    R6 = "R6"  # deal ended: re-route buyers
    R7 = "R7"  # deal gone quiet: review copy
    R8 = "R8"  # buyer contacted too often


class StepStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    DONE = "done"
    DISMISSED = "dismissed"
    SNOOZED = "snoozed"
    RESOLVED = "resolved"  # the trigger stopped firing before the broker acted on the step


class DismissReason(StrEnum):
    NOT_RELEVANT = "not_relevant"
    ALREADY_DONE = "already_done"
    WRONG_DATA = "wrong_data"
    BAD_TIMING = "bad_timing"


class Qualification(Base):
    """Latest computed tier for a buyer on a deal (or buyer-level credibility when deal_id is
    empty). Derived from events and facts, so it can be thrown away and recomputed."""

    __tablename__ = "qualification"
    __table_args__ = (
        UniqueConstraint("buyer_id", "deal_id", postgresql_nulls_not_distinct=True),
        CheckConstraint("(deal_id IS NULL) = (tier IS NULL)", name="tier_only_per_deal"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("buyer.id"))
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deal.id"), index=True)
    tier: Mapped[Tier | None] = mapped_column(str_enum(Tier, "tier"))
    criteria_json: Mapped[dict] = mapped_column(JSONB)  # funds, fit, engagement + reasons
    evidence_json: Mapped[list[dict]] = mapped_column(JSONB, default=list)  # [{kind, id}]
    rules_version: Mapped[str] = mapped_column(String(32))  # e.g. "qualification.v1"
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time


class NextStep(Base):
    """A suggestion from a next-step rule. Dealdesk drafts; the broker sends (principle 1)."""

    __tablename__ = "next_step"
    __table_args__ = (
        CheckConstraint(
            "(status = 'dismissed') = (dismiss_reason IS NOT NULL)", name="dismissed_has_reason"
        ),
        CheckConstraint(
            "(status = 'snoozed') = (snooze_until IS NOT NULL)", name="snoozed_has_date"
        ),
        CheckConstraint("(draft_edited IS NULL) = (draft_edited_at IS NULL)", name="edit_has_date"),
        # Don't propose the same rule + deal + buyer again while one is still open (SPEC F2).
        # Done, dismissed and resolved steps are closed.
        Index(
            "uq_next_step_one_open",
            "rule_id",
            "deal_id",
            "buyer_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where="status IN ('proposed', 'accepted', 'snoozed')",
        ),
        Index("ix_next_step_deal_id_status", "deal_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[RuleId] = mapped_column(str_enum(RuleId, "rule_id"))
    rules_version: Mapped[str] = mapped_column(String(32))  # e.g. "rules.v1"
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"))
    buyer_id: Mapped[int | None] = mapped_column(ForeignKey("buyer.id"))
    wording: Mapped[str] = mapped_column(Text)
    draft: Mapped[str | None] = mapped_column(Text)  # some rules suggest no message
    # The broker's own words for the draft. Kept apart from `draft`, which the sync
    # re-renders from the template, so a refresh never overwrites what the broker wrote.
    draft_edited: Mapped[str | None] = mapped_column(Text)
    draft_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # sim
    evidence_json: Mapped[list[dict]] = mapped_column(JSONB, default=list)  # [{kind, id}]
    status: Mapped[StepStatus] = mapped_column(
        str_enum(StepStatus, "status"), default=StepStatus.PROPOSED
    )
    dismiss_reason: Mapped[DismissReason | None] = mapped_column(
        str_enum(DismissReason, "dismiss_reason")
    )
    snooze_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DraftTemplate(Base):
    """Jinja template for one rule's draft. broker_id empty = firm default; set = 'my voice'."""

    __tablename__ = "draft_template"
    __table_args__ = (
        UniqueConstraint("rule_id", "broker_id", "version", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[RuleId] = mapped_column(str_enum(RuleId, "rule_id"))
    broker_id: Mapped[int | None] = mapped_column(ForeignKey("broker.id"))
    body_jinja: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column()
