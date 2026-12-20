"""F1 campaign tracker API: one deal's funnels, creating campaigns, concluding hypotheses.

The numbers come from dealdesk.tracker.funnel and are recomputed on every request from the
event log, so they move as the sim clock releases events; each response says which
FUNNEL_VERSION produced it. Campaign rows are not the event log: setting a conclusion or
ending a copy version updates the campaign in place (SPEC §8 keeps only events append-only).
"""

from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.api.brokers import CurrentBroker
from dealdesk.api.deals import PersonOut
from dealdesk.clock import SIM_START, WEEK, sim_now
from dealdesk.db import SessionDep
from dealdesk.models import Broker, Buyer, Campaign, Deal, Event, Touch
from dealdesk.models.campaign import (
    CampaignType,
    Conclusion,
    ExpectedDirection,
    FunnelMetric,
    TouchKind,
)
from dealdesk.models.core import DealStage
from dealdesk.models.events import PassReason
from dealdesk.quicklog.resolve import slugify
from dealdesk.tracker.funnel import (
    FUNNEL_VERSION,
    Activity,
    Comparison,
    Funnel,
    TouchAt,
    Verdict,
    Version,
    assign_ndas,
    campaign_funnel,
    compare,
    copy_funnels,
    first_and_last,
)

router = APIRouter(tags=["tracker"])

# Deals no longer for sale: no new marketing on them.
CLOSED = frozenset({DealStage.CLOSED_WON, DealStage.CLOSED_LOST, DealStage.WITHDRAWN})
# Which campaign types may list the buyers they reached when created.
TAKES_RECIPIENTS = frozenset({CampaignType.EMAIL_BLAST, CampaignType.DIRECT_OUTREACH})

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]  # required text
Trimmed = Annotated[
    str, StringConstraints(strip_whitespace=True)
]  # optional text; blank is dropped


# --- shapes ----------------------------------------------------------------------------------


class Status(StrEnum):
    BASELINE = "baseline"  # a deal's first copy version: nothing earlier to compare with
    OPEN = "open"  # testing a hypothesis, not yet concluded
    CONCLUDED = "concluded"


class Confounders(BaseModel):
    """What the broker ticks before concluding: things that could explain a change instead."""

    price_changed: bool = False
    seasonal: bool = False
    overlapping_campaign: bool = False  # another campaign ran at the same time


class CampaignOut(BaseModel):
    id: int
    type: CampaignType
    name: str
    handle: str  # what quick-log takes after camp:
    headline: str | None
    teaser: str | None
    description: str | None
    segment: str | None  # who an email blast went to
    hypothesis: str
    expected_metric: FunnelMetric
    expected_direction: ExpectedDirection
    started_at: datetime
    ended_at: datetime | None
    status: Status
    conclusion: Conclusion | None
    conclusion_note: str | None
    confounders: Confounders
    created_by: PersonOut


class StageOut(BaseModel):
    metric: FunnelMetric
    count: int
    rate: float | None  # share of n; None when n is 0
    low: float | None  # 95% Wilson interval
    high: float | None


class PassReasonOut(BaseModel):
    reason: PassReason
    count: int


class FunnelOut(BaseModel):
    n: int  # NDAs (copy versions) or buyers touched (other campaigns): every rate's denominator
    stages: list[StageOut]
    pass_reasons: list[PassReasonOut]  # most common first


class ComparisonOut(BaseModel):
    metric: FunnelMetric  # the one the hypothesis named
    verdict: Verdict
    as_expected: bool | None  # a clear change in the hypothesis's direction; None unless clear


class CopyVersionOut(BaseModel):
    campaign: CampaignOut
    live_days: float  # until it ended, or until now while it's live
    too_short: bool  # live under 3 days
    ndas_per_week: float
    funnel: FunnelOut
    vs_previous: ComparisonOut | None  # None for the first version


class CampaignFunnelOut(BaseModel):
    campaign: CampaignOut
    funnel: FunnelOut


class TouchOut(BaseModel):
    campaign_id: int
    campaign_name: str
    at: datetime


class AttributionOut(BaseModel):
    buyer: PersonOut
    first: TouchOut
    last: TouchOut  # the same as first when the buyer has one touch


class VersionCountOut(BaseModel):
    campaign_id: int | None  # the copy version; None for NDAs signed while none was live
    count: int


class WeekOut(BaseModel):
    week: int  # sim week; 0 and -1 are the history weeks before week 1
    starts_at: datetime
    ndas: list[VersionCountOut]  # first NDAs signed that week, per copy version; zeros left out


class TrackerOut(BaseModel):
    funnel_version: int
    now: datetime  # the sim time the numbers were computed at
    copy_versions: list[CopyVersionOut]  # oldest first
    unattributed_ndas: int  # signed while no copy version was live
    ndas_by_week: list[WeekOut]  # every week from the first copy version (or NDA) to now
    campaigns: list[CampaignFunnelOut]  # every other campaign, oldest first
    attribution: list[AttributionOut]  # buyers with at least one touch, by name


class CampaignRowOut(CampaignOut):
    deal_slug: str
    deal_name: str
    owner: PersonOut


class CopyIn(BaseModel):
    headline: Annotated[Text, Field(max_length=200)]
    teaser: Annotated[Trimmed, Field(max_length=500)] | None = None
    description: Annotated[Trimmed, Field(max_length=5000)] | None = None

    def stored(self) -> dict[str, str]:
        """As copy_json: blank parts left out."""
        return {k: v for k, v in self.model_dump().items() if v}


class CampaignIn(BaseModel):
    type: CampaignType
    name: Annotated[Text, Field(max_length=200)]
    hypothesis: Annotated[Text, Field(max_length=2000)]  # required (SPEC F1)
    expected_metric: FunnelMetric
    expected_direction: ExpectedDirection
    copy_: CopyIn | None = Field(default=None, alias="copy")  # listing copy only
    segment: Annotated[Text, Field(max_length=500)] | None = None  # email blast only
    recipient_buyer_ids: list[int] = Field(default=[], max_length=500)

    @model_validator(mode="after")
    def fits_the_type(self) -> Self:
        is_copy = self.type is CampaignType.LISTING_COPY
        if is_copy != (self.copy_ is not None):
            raise ValueError("Listing copy needs its copy (a headline at least); other types don't")
        if self.type is CampaignType.EMAIL_BLAST and self.segment is None:
            raise ValueError("An email blast needs a segment: who it goes to")
        if self.type is not CampaignType.EMAIL_BLAST and self.segment is not None:
            raise ValueError("Only an email blast has a segment")
        if self.recipient_buyer_ids and self.type not in TAKES_RECIPIENTS:
            raise ValueError("Only an email blast or direct outreach lists recipients")
        if not slugify(self.name):
            raise ValueError("The name needs at least one letter or digit")
        return self


class ConclusionIn(BaseModel):
    conclusion: Conclusion
    note: Annotated[str, Field(max_length=2000)] | None = None
    confounders: Confounders = Confounders()


# --- endpoints -------------------------------------------------------------------------------


@router.get("/deals/{slug}/tracker")
def read_tracker(slug: str, session: SessionDep) -> TrackerOut:
    """Everything F1 shows for one deal, computed at the current sim time."""
    deal = _deal(session, slug)
    now = sim_now(session)
    campaigns = _campaigns(session, [deal.id])
    activities = _activities(session, deal.id)
    touches = _touches(session, deal.id)
    statuses = _statuses([c for c, _ in campaigns])

    copies = [(c, by) for c, by in campaigns if c.type is CampaignType.LISTING_COPY]
    others = [(c, by) for c, by in campaigns if c.type is not CampaignType.LISTING_COPY]
    versions = [Version(c.id, c.started_at, c.ended_at) for c, _ in copies]
    result = copy_funnels(versions, activities, now)
    copy_versions = []
    for i, ((campaign, by), version) in enumerate(zip(copies, result.versions, strict=True)):
        vs = None
        if i > 0:
            previous = result.versions[i - 1]
            comparison = compare(
                previous, version, campaign.expected_metric, campaign.expected_direction
            )
            vs = _comparison(comparison)
        copy_versions.append(
            CopyVersionOut(
                campaign=_campaign_out(campaign, by, statuses),
                live_days=version.live_for.total_seconds() / 86400,
                too_short=version.too_short,
                ndas_per_week=version.ndas_per_week,
                funnel=_funnel(version.funnel),
                vs_previous=vs,
            )
        )

    names = {c.id: c.name for c, _ in campaigns}
    buyers = _buyer_names(session, {t.buyer_id for t in touches})
    attribution = [
        AttributionOut(
            buyer=PersonOut(id=buyer_id, name=buyers[buyer_id]),
            first=TouchOut(
                campaign_id=first.campaign_id, campaign_name=names[first.campaign_id], at=first.at
            ),
            last=TouchOut(
                campaign_id=last.campaign_id, campaign_name=names[last.campaign_id], at=last.at
            ),
        )
        for buyer_id, (first, last) in first_and_last(touches).items()
    ]
    attribution.sort(key=lambda row: (row.buyer.name, row.buyer.id))

    return TrackerOut(
        funnel_version=FUNNEL_VERSION,
        now=now,
        copy_versions=copy_versions,
        unattributed_ndas=result.unattributed_ndas,
        ndas_by_week=_ndas_by_week(versions, activities, now),
        campaigns=[
            CampaignFunnelOut(
                campaign=_campaign_out(c, by, statuses),
                funnel=_funnel(campaign_funnel(c.id, touches, activities)),
            )
            for c, by in others
        ],
        attribution=attribution,
    )


@router.post("/deals/{slug}/campaigns", status_code=201)
def create_campaign(
    slug: str, body: CampaignIn, session: SessionDep, broker: CurrentBroker
) -> CampaignOut:
    """Start a campaign or a new copy version now (sim time), as the acting broker.

    A new copy version ends the live one at the same moment, so exactly one is live. An email
    blast is a one-off send: it starts and ends now, like the seed's. Listed recipients get a
    `sent` touch each.
    """
    deal = _deal(session, slug)
    if deal.stage in CLOSED:
        raise HTTPException(
            409, f"{deal.name} is {deal.stage.value.replace('_', ' ')}: no new campaigns."
        )
    existing = session.scalars(select(Campaign).where(Campaign.deal_id == deal.id)).all()
    handle = slugify(body.name)
    if any(slugify(c.name) == handle for c in existing):
        raise HTTPException(409, f"{deal.name} already has a campaign called camp:{handle}.")
    recipients = list(dict.fromkeys(body.recipient_buyer_ids))  # drop repeats, keep order
    _require_buyers(session, recipients)

    now = sim_now(session)
    if body.type is CampaignType.LISTING_COPY:
        for live in existing:
            if live.type is CampaignType.LISTING_COPY and live.ended_at is None:
                live.ended_at = now
        session.flush()  # end it before the new one, or the one-live-copy index refuses
    campaign = Campaign(
        deal_id=deal.id,
        type=body.type,
        name=body.name,
        copy_json=body.copy_.stored() if body.copy_ else None,
        segment_json={"description": body.segment} if body.segment else None,
        hypothesis=body.hypothesis,
        expected_metric=body.expected_metric,
        expected_direction=body.expected_direction,
        started_at=now,
        ended_at=now if body.type is CampaignType.EMAIL_BLAST else None,
        created_by_broker_id=broker.id,
    )
    session.add(campaign)
    session.flush()
    session.add_all(
        Touch(campaign_id=campaign.id, buyer_id=b, kind=TouchKind.SENT, at=now) for b in recipients
    )
    session.commit()
    statuses = _statuses(list(existing) + [campaign])
    return _campaign_out(campaign, broker, statuses)


@router.put("/campaigns/{campaign_id}/conclusion")
def conclude(campaign_id: int, body: ConclusionIn, session: SessionDep) -> CampaignOut:
    """Close the loop on a hypothesis. Saving again replaces the earlier conclusion."""
    campaign = session.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, f"There is no campaign {campaign_id}.")
    campaign.conclusion = body.conclusion
    campaign.conclusion_note = (body.note or "").strip() or None
    campaign.confounders_json = body.confounders.model_dump()
    session.commit()
    siblings = session.scalars(select(Campaign).where(Campaign.deal_id == campaign.deal_id)).all()
    return _campaign_out(
        campaign, session.get_one(Broker, campaign.created_by_broker_id), _statuses(siblings)
    )


@router.get("/campaigns")
def list_campaigns(
    session: SessionDep,
    broker: CurrentBroker,
    scope: Annotated[Literal["mine", "firm"], Query()] = "mine",
) -> list[CampaignRowOut]:
    """Campaigns on the acting broker's deals (or the firm's): open hypotheses first, then
    the rest, newest first within each."""
    deals_query = select(Deal, Broker).join(Broker, Deal.owner_broker_id == Broker.id)
    if scope == "mine":
        deals_query = deals_query.where(Deal.owner_broker_id == broker.id)
    deals = {deal.id: (deal, owner) for deal, owner in session.execute(deals_query).all()}
    campaigns = _campaigns(session, list(deals))
    statuses = _statuses([c for c, _ in campaigns])
    rows = []
    for campaign, by in campaigns:
        deal, owner = deals[campaign.deal_id]
        rows.append(
            CampaignRowOut(
                **_campaign_out(campaign, by, statuses).model_dump(),
                deal_slug=deal.slug,
                deal_name=deal.name,
                owner=PersonOut(id=owner.id, name=owner.name),
            )
        )
    order = {Status.OPEN: 0, Status.CONCLUDED: 1, Status.BASELINE: 2}
    rows.sort(key=lambda r: (order[r.status], -r.started_at.timestamp(), -r.id))
    return rows


# --- loading ---------------------------------------------------------------------------------


def _deal(session: Session, slug: str) -> Deal:
    deal = session.scalar(select(Deal).where(Deal.slug == slug))
    if deal is None:
        raise HTTPException(404, f"There is no deal {slug!r}.")
    return deal


def _campaigns(session: Session, deal_ids: Sequence[int]) -> list[tuple[Campaign, Broker]]:
    rows = session.execute(
        select(Campaign, Broker)
        .join(Broker, Campaign.created_by_broker_id == Broker.id)
        .where(Campaign.deal_id.in_(deal_ids))
        .order_by(Campaign.started_at, Campaign.id)
    ).all()
    return [(c, by) for c, by in rows]


def _activities(session: Session, deal_id: int) -> list[Activity]:
    """The deal's buyer events, as the funnel reads them."""
    rows = session.execute(
        select(
            Event.occurred_at, Event.buyer_id, Event.type, Event.direction, Event.pass_reason
        ).where(Event.deal_id == deal_id, Event.buyer_id.is_not(None))
    ).all()
    return [Activity(*row) for row in rows]


def _touches(session: Session, deal_id: int) -> list[TouchAt]:
    """Every way a buyer was reached by one of the deal's campaigns: touch rows (blast sends,
    self-reported sources) and events logged against a campaign (quick-log's camp:)."""
    touch_rows = session.execute(
        select(Touch.campaign_id, Touch.buyer_id, Touch.at)
        .join(Campaign, Touch.campaign_id == Campaign.id)
        .where(Campaign.deal_id == deal_id)
    ).all()
    event_rows = session.execute(
        select(Event.campaign_id, Event.buyer_id, Event.occurred_at).where(
            Event.deal_id == deal_id, Event.campaign_id.is_not(None), Event.buyer_id.is_not(None)
        )
    ).all()
    return [TouchAt(*row) for row in [*touch_rows, *event_rows]]


def _buyer_names(session: Session, ids: set[int]) -> dict[int, str]:
    rows = session.execute(select(Buyer.id, Buyer.display_name).where(Buyer.id.in_(ids))).all()
    return dict(rows)


def _require_buyers(session: Session, ids: list[int]) -> None:
    """Recipients must be real buyers that haven't been merged into another record."""
    found = set(
        session.scalars(
            select(Buyer.id).where(Buyer.id.in_(ids), Buyer.merged_into_id.is_(None))
        ).all()
    )
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(422, f"No such buyers (or merged away): {missing}.")


# --- shaping ---------------------------------------------------------------------------------


def _statuses(campaigns: Sequence[Campaign]) -> dict[int, Status]:
    """Each campaign's status. A deal's first copy version is its baseline: there's nothing
    earlier to test it against, so it never waits for a conclusion."""
    first_copy: dict[int, Campaign] = {}
    for c in sorted(campaigns, key=lambda c: (c.started_at, c.id)):
        if c.type is CampaignType.LISTING_COPY:
            first_copy.setdefault(c.deal_id, c)
    baselines = {c.id for c in first_copy.values()}
    statuses = {}
    for c in campaigns:
        if c.conclusion is not None:
            statuses[c.id] = Status.CONCLUDED
        elif c.id in baselines:
            statuses[c.id] = Status.BASELINE
        else:
            statuses[c.id] = Status.OPEN
    return statuses


def _campaign_out(campaign: Campaign, by: Broker, statuses: dict[int, Status]) -> CampaignOut:
    copy = campaign.copy_json or {}
    return CampaignOut(
        id=campaign.id,
        type=campaign.type,
        name=campaign.name,
        handle=slugify(campaign.name),
        headline=copy.get("headline"),
        teaser=copy.get("teaser"),
        description=copy.get("description"),
        segment=(campaign.segment_json or {}).get("description"),
        hypothesis=campaign.hypothesis,
        expected_metric=campaign.expected_metric,
        expected_direction=campaign.expected_direction,
        started_at=campaign.started_at,
        ended_at=campaign.ended_at,
        status=statuses[campaign.id],
        conclusion=campaign.conclusion,
        conclusion_note=campaign.conclusion_note,
        confounders=Confounders(**(campaign.confounders_json or {})),
        created_by=PersonOut(id=by.id, name=by.name),
    )


def _funnel(f: Funnel) -> FunnelOut:
    return FunnelOut(
        n=f.n,
        stages=[
            StageOut(
                metric=metric,
                count=stage.count,
                rate=stage.rate,
                low=stage.interval.low if stage.interval else None,
                high=stage.interval.high if stage.interval else None,
            )
            for metric, stage in f.stages.items()
        ],
        pass_reasons=[
            PassReasonOut(reason=reason, count=n)
            for reason, n in sorted(f.pass_reasons.items(), key=lambda item: (-item[1], item[0]))
        ],
    )


def _ndas_by_week(
    versions: list[Version], activities: list[Activity], now: datetime
) -> list[WeekOut]:
    """Weekly NDA counts split by copy version, for the before/after chart.

    Weeks run from the earliest copy version start (or NDA, if earlier) to the week `now` is
    in, with empty weeks included so the chart's x-axis has no gaps. Before the clock moves,
    `now` is the start of week 1, and the last week shown is week 0.
    """
    signed = assign_ndas(versions, activities)
    starts = [v.started_at for v in versions] + [nda.at for nda in signed]
    if not starts:
        return []
    counts: dict[int, Counter[int | None]] = defaultdict(Counter)
    for nda in signed:
        counts[_week_number(nda.at)][nda.campaign_id] += 1
    last = _week_number(now - timedelta(microseconds=1))  # "now" is the instant a week ends
    return [
        WeekOut(
            week=week,
            starts_at=SIM_START + (week - 1) * WEEK,
            ndas=[
                VersionCountOut(campaign_id=campaign_id, count=n)
                for campaign_id, n in counts[week].items()
            ],
        )
        for week in range(_week_number(min(starts)), last + 1)
    ]


def _week_number(moment: datetime) -> int:
    """The sim week a moment falls in. Unlike clock.week_of, the history weeks before week 1
    keep their own numbers (0, -1) instead of all becoming 0, so the chart can tell them apart.
    """
    return (moment - SIM_START) // WEEK + 1


def _comparison(c: Comparison) -> ComparisonOut:
    return ComparisonOut(metric=c.metric, verdict=c.verdict, as_expected=c.as_expected)
