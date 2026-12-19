"""Core tables: brokers, deals, deal stage history and the simulated clock."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dealdesk.db import Base


def str_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """Store an enum as text with a CHECK constraint, not a native Postgres enum type."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda members: [m.value for m in members],
        length=32,
    )


class BusinessModel(StrEnum):
    ECOM = "ecom"
    SAAS = "saas"
    CONTENT = "content"
    AGENCY = "agency"


class DealStage(StrEnum):
    ONBOARDING = "onboarding"
    LIVE = "live"
    LOI = "loi"
    DD = "dd"
    CLOSED_WON = "closed_won"
    CLOSED_LOST = "closed_lost"
    WITHDRAWN = "withdrawn"


class Broker(Base):
    __tablename__ = "broker"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), unique=True)  # stored lowercased
    password_hash: Mapped[str] = mapped_column(String(255))

    deals: Mapped[list["Deal"]] = relationship(back_populates="owner")


class Deal(Base):
    __tablename__ = "deal"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)
    business_model: Mapped[BusinessModel] = mapped_column(str_enum(BusinessModel, "business_model"))
    asking_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    ttm_revenue: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    ttm_profit: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    stage: Mapped[DealStage] = mapped_column(
        str_enum(DealStage, "stage"), default=DealStage.ONBOARDING
    )
    profile_json: Mapped[dict] = mapped_column(JSONB, default=dict)

    owner: Mapped[Broker] = relationship(back_populates="deals")


class DealStageChange(Base):
    """Append-only history of stage moves; Deal.stage holds the current one."""

    __tablename__ = "deal_stage_change"

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    from_stage: Mapped[DealStage | None] = mapped_column(str_enum(DealStage, "from_stage"))
    to_stage: Mapped[DealStage] = mapped_column(str_enum(DealStage, "to_stage"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sim time
    by_broker_id: Mapped[int] = mapped_column(ForeignKey("broker.id"))


class SimClock(Base):
    """The single row holding the simulation's current time (SPEC F0.2)."""

    __tablename__ = "sim_clock"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("current_week >= 0", name="week_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    current_week: Mapped[int] = mapped_column(default=0)
    sim_now: Mapped[datetime] = mapped_column(DateTime(timezone=True))
