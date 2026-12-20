"""Matching @buyer, #deal and camp: to rows, on a small hand-built database."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from dealdesk.clock import week_start
from dealdesk.models import Broker, Buyer, BuyerIdentity, Campaign, Deal
from dealdesk.models.buyer import IdentityKind
from dealdesk.models.campaign import CampaignType, ExpectedDirection, FunnelMetric
from dealdesk.models.core import BusinessModel, DealStage
from dealdesk.quicklog.parser import parse
from dealdesk.quicklog.resolve import Status, resolve

WEEK_1 = week_start(1) + timedelta(hours=10)


class World:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.nigel = Broker(name="Nigel", email="nigel@dealdesk.test", password_hash="!")
        db.add(self.nigel)
        db.flush()
        self.ava_l = self.buyer("Ava Lindqvist")
        self.ava_b = self.buyer("Ava Brennan")
        self.daniel = self.buyer("Daniel Okafor")
        merged = self.buyer("Dana Merged")
        merged.merged_into_id = self.daniel.id
        self.sync = self.deal("Bluepine Sync", "bluepine-sync", aliases=["bps"])
        self.invoicing = self.deal("Bluepine Invoicing", "bluepine-invoicing")
        self.toys = self.deal("Amberfold Toys", "amberfold-toys")
        self.v1 = self.campaign("Listing v1")
        self.blast = self.campaign("Week 3 email to active buyers")
        db.flush()

    def buyer(self, name: str) -> Buyer:
        buyer = Buyer(display_name=name, created_by_broker_id=self.nigel.id, created_at=WEEK_1)
        self.db.add(buyer)
        self.db.flush()
        handle = name.lower().replace(" ", "")
        for kind, value in ((IdentityKind.NAME, name.lower()), (IdentityKind.PLATFORM, handle)):
            self.db.add(BuyerIdentity(buyer_id=buyer.id, kind=kind, value_normalised=value))
        return buyer

    def deal(self, name: str, slug: str, aliases: list[str] | None = None) -> Deal:
        deal = Deal(
            owner_broker_id=self.nigel.id,
            name=name,
            slug=slug,
            aliases=aliases or [],
            business_model=BusinessModel.SAAS,
            stage=DealStage.LIVE,
            asking_price=Decimal(200_000),
        )
        self.db.add(deal)
        self.db.flush()
        return deal

    def campaign(self, name: str) -> Campaign:
        campaign = Campaign(
            deal_id=self.sync.id,
            type=CampaignType.DIRECT_OUTREACH,
            name=name,
            hypothesis="Test.",
            expected_metric=FunnelMetric.NDA_SIGNED,
            expected_direction=ExpectedDirection.INCREASE,
            started_at=WEEK_1,
            created_by_broker_id=self.nigel.id,
        )
        self.db.add(campaign)
        self.db.flush()
        return campaign


@pytest.fixture
def world(db: Session) -> World:
    return World(db)


def check(db: Session, line: str):
    return resolve(db, parse(line))


# --- buyers ----------------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["avalindqvist", "lindqvist", "lindq", "avaL"])
def test_buyer_found_by_handle_or_name_word(db, world, typed):
    result = check(db, f"@{typed} #bluepine-sync msg")
    assert (result.buyer.status, result.buyer.id) == (Status.FOUND, world.ava_l.id)
    assert result.buyer.label == "Ava Lindqvist"


def test_buyer_shared_first_name_is_ambiguous(db, world):
    result = check(db, "@ava #bluepine-sync msg")
    assert result.buyer.status is Status.AMBIGUOUS
    assert [c.label for c in result.buyer.candidates] == ["Ava Brennan", "Ava Lindqvist"]
    assert [c.handle for c in result.buyer.candidates] == ["avabrennan", "avalindqvist"]
    assert not result.ok
    assert "pick one" in result.problems[0]


def test_unknown_buyer_is_new_with_suggestions(db, world):
    result = check(db, "@danielokafr #bluepine-sync msg")
    assert result.buyer.status is Status.NEW
    assert [c.label for c in result.buyer.candidates] == ["Daniel Okafor"]
    assert result.creates_buyer
    assert result.ok  # creating a buyer is confirmed when saving, not a problem


def test_merged_buyers_never_match(db, world):
    result = check(db, "@dana #bluepine-sync msg")
    assert result.buyer.status is Status.NEW


# --- deals -----------------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["bluepine-sync", "bps", "bluepine-s", "amber"])
def test_deal_found_by_slug_alias_or_unique_prefix(db, world, typed):
    assert check(db, f"#{typed} call").deal.status is Status.FOUND


def test_deal_shared_prefix_is_ambiguous(db, world):
    result = check(db, "#bluepine call")
    assert result.deal.status is Status.AMBIGUOUS
    assert [c.handle for c in result.deal.candidates] == ["bluepine-invoicing", "bluepine-sync"]
    assert not result.ok


def test_deal_typo_suggests_the_closest(db, world):
    result = check(db, "#bluepine-snyc call")
    assert result.deal.status is Status.NOT_FOUND
    assert result.deal.candidates[0].handle == "bluepine-sync"
    assert "no deal #bluepine-snyc" in result.problems[0]


# --- campaigns -------------------------------------------------------------------------------


def test_campaign_found_by_name_slug(db, world):
    result = check(db, "@daniel #bluepine-sync nda camp:week-3")
    assert (result.campaign.status, result.campaign.id) == (Status.FOUND, world.blast.id)
    assert result.ok


def test_campaign_must_exist_on_the_deal(db, world):
    result = check(db, "@daniel #amberfold-toys nda camp:listing-v1")
    assert result.campaign.status is Status.NOT_FOUND
    assert "has no campaign" in result.problems[0]


def test_campaign_needs_a_deal(db, world):
    result = check(db, "@daniel msg camp:listing-v1")
    assert result.campaign is None
    assert "needs a #deal" in result.problems[0]


def test_parser_problems_still_count(db, world):
    result = check(db, "@daniel #bluepine-sync")
    assert result.problems == []
    assert not result.ok  # nothing says what happened
