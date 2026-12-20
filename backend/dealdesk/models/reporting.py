"""Reporting and background work: weekly digests, confidence pulses and the job queue."""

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
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dealdesk.db import Base
from dealdesk.models.core import str_enum


class JobKind(StrEnum):
    IMPORT_DOCUMENT = "import_document"
    RUN_EXTRACTION = "run_extraction"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Digest(Base):
    """A broker's weekly round-up, frozen when generated. Later data never rewrites it (F2)."""

    __tablename__ = "digest"
    __table_args__ = (
        UniqueConstraint("broker_id", "sim_week"),
        CheckConstraint("sim_week >= 1", name="week_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))
    sim_week: Mapped[int] = mapped_column()
    payload_json: Mapped[dict] = mapped_column(JSONB)  # everything the digest page shows
    rules_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time


class ConfidencePulse(Base):
    """'I know the next best step for this deal', scored 1-5 once per deal per week (S1)."""

    __tablename__ = "confidence_pulse"
    __table_args__ = (
        UniqueConstraint("broker_id", "deal_id", "sim_week"),
        CheckConstraint("score BETWEEN 1 AND 5", name="score_1_to_5"),
        CheckConstraint("sim_week >= 0", name="week_not_negative"),  # week 0 = baseline
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    sim_week: Mapped[int] = mapped_column()
    score: Mapped[int] = mapped_column()
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time


class Job(Base):
    """Background work, polled by a worker with SELECT ... FOR UPDATE SKIP LOCKED (SPEC §8).

    Uses real time, not sim time: it tracks the machine doing the work, not the simulation.
    """

    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        CheckConstraint("status != 'running' OR locked_at IS NOT NULL", name="running_is_locked"),
        # Small index over waiting jobs only, so the worker's poll stays fast.
        Index("ix_job_queued", "id", postgresql_where="status = 'queued'"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[JobKind] = mapped_column(str_enum(JobKind, "kind"))
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    payload_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "status"), default=JobStatus.QUEUED
    )
    attempts: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
