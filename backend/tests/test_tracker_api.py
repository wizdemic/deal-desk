"""F1 tracker API: funnels per copy version and campaign, creating campaigns, conclusions."""

from collections import Counter
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.clock import get_clock, week_start
from dealdesk.models import Broker, Buyer, Campaign, Deal, Event, Touch
from dealdesk.models.campaign import CampaignType, ExpectedDirection, FunnelMetric, TouchKind
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.seed.load import load_world
from dealdesk.seed.storylines import cast, default_storylines
from dealdesk.seed.world import build_world
from dealdesk.simulation import advance_week

W1 = week_start(1)


def hours(n: float) -> timedelta:
    return timedelta(hours=n)


class World:
    """Nigel's live deal with copy v1 (weeks 0-1) and v2 (from week 2), a blast, and buyers."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        self.alex = Broker(name="Alex Tan", email="alex@dealdesk.test", password_hash="!")
        db.add_all([self.nigel, self.alex])
        db.flush()
        self.deal = self._deal("Bluepine Sync", self.nigel)
        self.other = self._deal("Mosswick SEO Studio", self.alex)
        self.buyers = [
            Buyer(display_name=name, created_by_broker_id=self.nigel.id, created_at=W1)
            for name in ("Ava Lindqvist", "Ben Okafor", "Chen Wei", "Dana Ruiz")
        ]
        db.add_all(self.buyers)
        db.flush()
        self.v1 = self.campaign(
            "Listing v1", CampaignType.LISTING_COPY, W1 - timedelta(days=7), W1 + timedelta(days=7)
        )
        self.v2 = self.campaign("Listing v2", CampaignType.LISTING_COPY, W1 + timedelta(days=7))
        get_clock(db).sim_now = week_start(4)  # weeks 1-3 have happened

    def _deal(self, name: str, owner: Broker) -> Deal:
        deal = Deal(
            owner_broker_id=owner.id,
            name=name,
            slug=name.lower().replace(" ", "-"),
            business_model=BusinessModel.SAAS,
            stage=DealStage.LIVE,
            asking_price=Decimal("250000.00"),
            profile_json={},
        )
        self.db.add(deal)
        self.db.flush()
        return deal

    def campaign(self, name, type_, started, ended=None, deal=None, **fields) -> Campaign:
        if type_ is CampaignType.LISTING_COPY:
            fields.setdefault("copy_json", {"headline": name})
        if type_ is CampaignType.EMAIL_BLAST:
            fields.setdefault("segment_json", {"description": "SaaS buyers"})
        campaign = Campaign(
            deal_id=(deal or self.deal).id,
            type=type_,
            name=name,
            hypothesis=fields.pop("hypothesis", "New copy lifts contacts."),
            expected_metric=FunnelMetric.BUYER_INITIATED_CONTACT,
            expected_direction=ExpectedDirection.INCREASE,
            started_at=started,
            ended_at=ended,
            created_by_broker_id=self.nigel.id,
            **fields,
        )
        self.db.add(campaign)
        self.db.flush()
        return campaign

    def event(self, buyer: Buyer, type_: EventType, at, direction=Direction.INBOUND, **fields):
        self.db.add(
            Event(
                occurred_at=at,
                ingested_at=at,
                broker_id=self.nigel.id,
                deal_id=self.deal.id,
                buyer_id=buyer.id,
                type=type_,
                direction=direction,
                **fields,
            )
        )
        self.db.flush()


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def as_nigel(world: World) -> dict[str, str]:
    return {"X-Broker-Id": str(world.nigel.id)}


def stage(funnel: dict, metric: str) -> dict:
    return next(s for s in funnel["stages"] if s["metric"] == metric)


# --- reading the tracker -------------------------------------------------------------------


def test_tracker_splits_ndas_by_copy_version_and_compares(client: TestClient, world: World):
    ava, ben, chen, _ = world.buyers
    world.event(ava, EventType.NDA_SIGNED, W1 + hours(10))  # v1
    world.event(ava, EventType.DILIGENCE_QUESTION, W1 + hours(30))
    world.event(ben, EventType.NDA_SIGNED, W1 + timedelta(days=8))  # v2
    world.event(ben, EventType.PASS, W1 + timedelta(days=9), pass_reason=PassReason.VALUATION)
    world.event(chen, EventType.NDA_SIGNED, W1 + timedelta(days=9))  # v2
    world.event(chen, EventType.CALL, W1 + timedelta(days=10), Direction.OUTBOUND)

    body = client.get("/api/deals/bluepine-sync/tracker").json()
    assert body["funnel_version"] == 1
    assert body["now"].startswith("2027-01-25")  # week_start(4)
    v1, v2 = body["copy_versions"]
    assert (v1["campaign"]["name"], v1["funnel"]["n"]) == ("Listing v1", 1)
    assert stage(v1["funnel"], "buyer_initiated_contact")["count"] == 1
    assert v1["campaign"]["status"] == "baseline"
    assert v1["vs_previous"] is None
    assert (v2["funnel"]["n"], stage(v2["funnel"], "call_held")["count"]) == (2, 1)
    assert v2["funnel"]["pass_reasons"] == [{"reason": "valuation", "count": 1}]
    assert v2["live_days"] == pytest.approx(14.0)  # from week 2 until now (start of week 4)
    assert v2["vs_previous"] == {
        "metric": "buyer_initiated_contact",
        "verdict": "not_enough_evidence",
        "as_expected": None,
    }
    assert v2["campaign"]["status"] == "open"
    assert v2["campaign"]["handle"] == "listing-v2"


def test_ndas_by_week_split_by_version_with_empty_weeks_kept(client, world):
    ava, ben, chen, dana = world.buyers
    world.event(ava, EventType.NDA_SIGNED, W1 + hours(10))  # week 1, v1
    world.event(ben, EventType.NDA_SIGNED, W1 + timedelta(days=8))  # week 2, v2
    world.event(chen, EventType.NDA_SIGNED, W1 + timedelta(days=9))  # week 2, v2
    world.event(chen, EventType.NDA_SIGNED, W1 + timedelta(days=16))  # repeat NDA: not counted
    weeks = client.get("/api/deals/bluepine-sync/tracker").json()["ndas_by_week"]
    # v1 started in week 0; the clock is at the start of week 4, so week 3 is the last.
    assert [(w["week"], w["ndas"]) for w in weeks] == [
        (0, []),
        (1, [{"campaign_id": world.v1.id, "count": 1}]),
        (2, [{"campaign_id": world.v2.id, "count": 2}]),
        (3, []),
    ]
    assert weeks[1]["starts_at"].startswith("2027-01-04")
    assert weeks[0]["starts_at"].startswith("2026-12-28")


def test_ndas_by_week_is_empty_for_a_deal_with_no_copy_or_ndas(client, world):
    body = client.get("/api/deals/mosswick-seo-studio/tracker").json()
    assert body["ndas_by_week"] == []


def test_rates_come_with_intervals_and_are_absent_for_an_empty_version(client, world):
    world.event(world.buyers[0], EventType.NDA_SIGNED, W1 + hours(10))
    v1, v2 = client.get("/api/deals/bluepine-sync/tracker").json()["copy_versions"]
    contact = stage(v1["funnel"], "buyer_initiated_contact")
    assert (contact["count"], contact["rate"], contact["low"]) == (0, 0.0, 0.0)
    assert contact["high"] == pytest.approx(0.7935, abs=1e-4)  # Wilson 0/1
    assert stage(v2["funnel"], "offer") == {
        "metric": "offer",
        "count": 0,
        "rate": None,
        "low": None,
        "high": None,
    }


def test_blast_funnel_and_first_last_attribution(client, world):
    ava, ben, _, dana = world.buyers
    blast = world.campaign(
        "Week 2 email", CampaignType.EMAIL_BLAST, W1 + timedelta(days=8), W1 + timedelta(days=8)
    )
    for buyer in (ava, dana):
        world.db.add(
            Touch(campaign_id=blast.id, buyer_id=buyer.id, kind=TouchKind.SENT, at=blast.started_at)
        )
    world.event(dana, EventType.NDA_SIGNED, W1 + timedelta(days=9))
    # Ava later says she came from v2 via quick-log's camp:, an event linked to the campaign.
    world.event(ava, EventType.NOTE, W1 + timedelta(days=12), None, campaign_id=world.v2.id)

    body = client.get("/api/deals/bluepine-sync/tracker").json()
    (row,) = body["campaigns"]
    assert row["campaign"]["segment"] == "SaaS buyers"
    assert row["funnel"]["n"] == 2
    assert stage(row["funnel"], "nda_signed")["count"] == 1
    attribution = {a["buyer"]["name"]: a for a in body["attribution"]}
    assert list(attribution) == ["Ava Lindqvist", "Dana Ruiz"]  # by name; Ben has no touch
    assert attribution["Ava Lindqvist"]["first"]["campaign_name"] == "Week 2 email"
    assert attribution["Ava Lindqvist"]["last"]["campaign_name"] == "Listing v2"
    assert attribution["Dana Ruiz"]["first"] == attribution["Dana Ruiz"]["last"]


def test_tracker_ignores_other_deals_and_unknown_deals_are_404(client, world):
    world.campaign("Listing v1", CampaignType.LISTING_COPY, W1, deal=world.other)
    assert len(client.get("/api/deals/bluepine-sync/tracker").json()["copy_versions"]) == 2
    assert client.get("/api/deals/nope/tracker").status_code == 404


# --- creating campaigns ----------------------------------------------------------------------


COPY_V3 = {
    "type": "listing_copy",
    "name": "Listing v3",
    "hypothesis": "Leading with churn under 2% lifts buyer-initiated contacts.",
    "expected_metric": "buyer_initiated_contact",
    "expected_direction": "increase",
    "copy": {"headline": "SaaS with churn under 2%", "teaser": "  "},
}


def test_new_copy_version_ends_the_live_one_at_sim_now(client, world):
    response = client.post(
        "/api/deals/bluepine-sync/campaigns", json=COPY_V3, headers=as_nigel(world)
    )
    assert response.status_code == 201
    body = response.json()
    assert body["started_at"].startswith("2027-01-25")
    assert body["ended_at"] is None
    assert (body["headline"], body["status"], body["created_by"]["name"]) == (
        "SaaS with churn under 2%",
        "open",
        "Nigel",
    )
    world.db.refresh(world.v2)
    assert world.v2.ended_at == week_start(4)
    stored = world.db.get(Campaign, body["id"])
    assert stored.copy_json == {"headline": "SaaS with churn under 2%"}  # blank teaser dropped
    versions = client.get("/api/deals/bluepine-sync/tracker").json()["copy_versions"]
    assert [v["campaign"]["name"] for v in versions] == ["Listing v1", "Listing v2", "Listing v3"]


def test_email_blast_is_one_off_and_records_sent_touches(client, world):
    ava, ben, *_ = world.buyers
    blast = {
        "type": "email_blast",
        "name": "Week 4 email",
        "hypothesis": "Buyers active on SaaS deals will sign more NDAs.",
        "expected_metric": "nda_signed",
        "expected_direction": "increase",
        "segment": "Active SaaS buyers",
        "recipient_buyer_ids": [ava.id, ben.id, ava.id],
    }
    body = client.post(
        "/api/deals/bluepine-sync/campaigns", json=blast, headers=as_nigel(world)
    ).json()
    assert body["ended_at"] == body["started_at"]
    touches = world.db.scalars(select(Touch).where(Touch.campaign_id == body["id"])).all()
    assert sorted(t.buyer_id for t in touches) == [ava.id, ben.id]  # the repeat is dropped
    assert {t.kind for t in touches} == {TouchKind.SENT}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"hypothesis": "   "}, "at least 1 character"),
        ({"copy": None}, "Listing copy needs its copy"),
        ({"type": "external_post"}, "Listing copy needs its copy"),
        ({"segment": "x"}, "Only an email blast has a segment"),
        ({"recipient_buyer_ids": [1]}, "Only an email blast or direct outreach"),
        ({"name": "!!!"}, "at least one letter or digit"),
    ],
)
def test_campaign_input_is_checked(client, world, change, message):
    response = client.post(
        "/api/deals/bluepine-sync/campaigns", json={**COPY_V3, **change}, headers=as_nigel(world)
    )
    assert response.status_code == 422
    assert message in response.text


def test_email_blast_without_segment_is_refused(client, world):
    body = {**COPY_V3, "type": "email_blast", "copy": None}
    response = client.post("/api/deals/bluepine-sync/campaigns", json=body, headers=as_nigel(world))
    assert response.status_code == 422
    assert "needs a segment" in response.text


def test_name_clashing_with_quicklog_handle_is_refused(client, world):
    response = client.post(
        "/api/deals/bluepine-sync/campaigns",
        json={**COPY_V3, "name": "LISTING  V2!"},  # same handle as "Listing v2"
        headers=as_nigel(world),
    )
    assert response.status_code == 409
    assert "camp:listing-v2" in response.json()["detail"]


def test_unknown_or_merged_recipients_are_refused(client, world):
    ava, ben, *_ = world.buyers
    ben.merged_into_id = ava.id
    body = {
        **COPY_V3,
        "type": "direct_outreach",
        "copy": None,
        "recipient_buyer_ids": [ava.id, ben.id, 999999],
    }
    response = client.post("/api/deals/bluepine-sync/campaigns", json=body, headers=as_nigel(world))
    assert response.status_code == 422
    assert str(ben.id) in response.json()["detail"] and "999999" in response.json()["detail"]


def test_no_campaigns_on_a_withdrawn_deal_and_broker_required(client, world):
    assert client.post("/api/deals/bluepine-sync/campaigns", json=COPY_V3).status_code == 401
    world.deal.stage = DealStage.WITHDRAWN
    response = client.post(
        "/api/deals/bluepine-sync/campaigns", json=COPY_V3, headers=as_nigel(world)
    )
    assert response.status_code == 409
    assert "withdrawn" in response.json()["detail"]


# --- concluding ------------------------------------------------------------------------------


def test_conclusion_closes_the_hypothesis_and_can_be_revised(client, world):
    url = f"/api/campaigns/{world.v2.id}/conclusion"
    first = {
        "conclusion": "inconclusive",
        "note": "  ",
        "confounders": {"seasonal": True},
    }
    body = client.put(url, json=first).json()
    assert (body["status"], body["conclusion"], body["conclusion_note"]) == (
        "concluded",
        "inconclusive",
        None,
    )
    assert body["confounders"] == {
        "price_changed": False,
        "seasonal": True,
        "overlapping_campaign": False,
    }
    revised = client.put(url, json={"conclusion": "supported", "note": "Held for 4 weeks."}).json()
    assert (revised["conclusion"], revised["conclusion_note"]) == ("supported", "Held for 4 weeks.")
    assert revised["confounders"]["seasonal"] is False  # the whole conclusion is replaced
    assert client.put("/api/campaigns/999999/conclusion", json=first).status_code == 404
    assert client.put(url, json={"conclusion": "maybe"}).status_code == 422


# --- the campaigns list ----------------------------------------------------------------------


def test_campaigns_list_puts_open_hypotheses_first(client, world):
    world.campaign("Listing v1", CampaignType.LISTING_COPY, W1, deal=world.other)
    world.campaign(
        "Week 3 email",
        CampaignType.EMAIL_BLAST,
        W1 + timedelta(days=15),
        W1 + timedelta(days=15),
        conclusion="not_supported",
    )
    mine = client.get("/api/campaigns", headers=as_nigel(world)).json()
    assert [(r["name"], r["status"]) for r in mine] == [
        ("Listing v2", "open"),
        ("Week 3 email", "concluded"),
        ("Listing v1", "baseline"),
    ]
    assert (mine[0]["deal_slug"], mine[0]["owner"]["name"]) == ("bluepine-sync", "Nigel")
    firm = client.get("/api/campaigns?scope=firm", headers=as_nigel(world)).json()
    assert len(firm) == 4
    assert {r["deal_name"] for r in firm} == {"Bluepine Sync", "Mosswick SEO Studio"}


# --- end to end on the seed --------------------------------------------------------------------


def test_seed_copy_lift_shows_a_winner_after_8_weeks(db: Session, client: TestClient):
    world = build_world(seed=42, storylines=default_storylines())
    load_world(db, world)
    for week in range(1, 9):
        advance_week(db, week)
    slug = cast(world)["copy_lift"].key

    body = client.get(f"/api/deals/{slug}/tracker").json()
    v1, v2 = body["copy_versions"]
    assert (v1["funnel"]["n"], stage(v1["funnel"], "buyer_initiated_contact")["count"]) == (25, 3)
    assert (v2["funnel"]["n"], stage(v2["funnel"], "buyer_initiated_contact")["count"]) == (25, 15)
    assert v2["vs_previous"]["verdict"] == "clearly_higher"
    assert v2["vs_previous"]["as_expected"] is True

    # The chart covers history weeks -1 and 0 through week 8, and adds up to the funnels' n.
    weeks = body["ndas_by_week"]
    assert [w["week"] for w in weeks] == list(range(-1, 9))
    per_version = Counter()
    for w in weeks:
        for c in w["ndas"]:
            per_version[c["campaign_id"]] += c["count"]
    assert per_version == {v1["campaign"]["id"]: 25, v2["campaign"]["id"]: 25}
    assert all(c["campaign_id"] == v2["campaign"]["id"] for w in weeks[5:] for c in w["ndas"])
