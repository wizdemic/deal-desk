"""Writes a built seed world to the database, then releases the history before week 1.

After loading, the clock is at week 0 (sim time = the start of week 1): every deal has its
listing copy v1, its checklist and two weeks of history; the rest of the script waits in
`sim_timeline_item` until "Advance to week N" releases it.
"""

import re
from collections import Counter
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from dealdesk.clock import SIM_START, get_clock, week_start
from dealdesk.db import Base
from dealdesk.models import (
    Broker,
    Buyer,
    BuyerIdentity,
    ChecklistItem,
    ChecklistTemplate,
    Deal,
    SimTimelineItem,
)
from dealdesk.models.buyer import IdentityKind
from dealdesk.seed import catalog
from dealdesk.seed.world import HISTORY_WEEKS, World
from dealdesk.simulation import release_due

NO_PASSWORD = "!"  # login comes in slice 3; no password hash can ever equal "!"
CHECKLIST_VERSION = 1

# Payload fields holding a world key, the field they become, and which ids to look in.
KEY_FIELDS = {
    "broker_key": ("broker_id", "broker"),
    "by_broker_key": ("by_broker_id", "broker"),
    "created_by_broker_key": ("created_by_broker_id", "broker"),
    "deal_key": ("deal_id", "deal"),
    "buyer_key": ("buyer_id", "buyer"),
    "recipient_buyer_keys": ("recipient_buyer_ids", "buyer"),  # a list of keys
    "for_buyer_keys": ("for_buyer_ids", "buyer"),  # who a checklist request is for
}

type Ids = dict[str, dict[str, int]]  # "broker" | "deal" | "buyer" -> world key -> database id


class SeedError(RuntimeError):
    """The seed can't be loaded, for example because the database already has data."""


def load_world(session: Session, world: World) -> Counter[str]:
    """Insert the world into an empty database and release its history. Doesn't commit."""
    _require_empty(session)
    get_clock(session)  # creates the clock at week 0
    ids: Ids = {"broker": {}, "deal": {}, "buyer": {}}
    counts: Counter[str] = Counter()

    for spec in world.brokers:
        broker = Broker(name=spec.name, email=spec.email, password_hash=NO_PASSWORD)
        session.add(broker)
        session.flush()  # gives the row its id
        ids["broker"][spec.key] = broker.id
    counts["brokers"] = len(world.brokers)

    first_broker = _first_broker_per_buyer(world)
    for spec in world.buyers:
        buyer = Buyer(
            display_name=spec.display_name,
            created_by_broker_id=ids["broker"][first_broker.get(spec.key, world.you.key)],
            created_at=week_start(HISTORY_WEEKS[0]),  # known to the firm before the history
        )
        session.add(buyer)
        session.flush()
        ids["buyer"][spec.key] = buyer.id
        for kind, value in _identities(spec.display_name):
            session.add(BuyerIdentity(buyer_id=buyer.id, kind=kind, value_normalised=value))
    counts["buyers"] = len(world.buyers)

    for model, items in catalog.CHECKLISTS.items():
        session.add(
            ChecklistTemplate(
                business_model=model,
                version=CHECKLIST_VERSION,
                items_json=[{"key": key, "label": label} for key, label in items],
            )
        )

    for spec in world.deals:
        deal = Deal(
            owner_broker_id=ids["broker"][spec.owner_key],
            name=spec.name,
            slug=spec.key,
            business_model=spec.business_model,
            asking_price=Decimal(spec.asking_price),
            ttm_revenue=Decimal(spec.ttm_revenue),
            ttm_profit=Decimal(spec.ttm_profit),
            stage=spec.stage,
            profile_json={"niche": spec.niche},
        )
        session.add(deal)
        session.flush()
        ids["deal"][spec.key] = deal.id
        for key, label in catalog.CHECKLISTS[spec.business_model]:
            session.add(ChecklistItem(deal_id=deal.id, key=key, label=label))
            counts["checklist_items"] += 1
    counts["deals"] = len(world.deals)

    for item in world.script:
        session.add(
            SimTimelineItem(
                release_at=item.release_at, kind=item.kind, payload_json=_resolve(item.payload, ids)
            )
        )
    session.flush()
    counts["timeline_items"] = len(world.script)

    counts["released_before_week_1"] = release_due(session, SIM_START).total()
    return counts


def reset(session: Session) -> None:
    """Empty every table except Alembic's, and restart the ids at 1. Doesn't commit."""
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


# --- helpers ---------------------------------------------------------------------------------


def _require_empty(session: Session) -> None:
    for model in (Broker, Deal, SimTimelineItem):
        if session.scalar(select(func.count()).select_from(model)):
            raise SeedError(
                f"The database already has {model.__tablename__} rows. "
                "Run with --reset to replace everything with a fresh seed."
            )


def _first_broker_per_buyer(world: World) -> dict[str, str]:
    """The broker each buyer first dealt with: they're recorded as adding that buyer."""
    first: dict[str, str] = {}
    for item in world.script:  # already in time order
        p = item.payload
        if "buyer_key" in p and "broker_key" in p:
            first.setdefault(p["buyer_key"], p["broker_key"])
    return first


def _identities(display_name: str) -> list[tuple[IdentityKind, str]]:
    """How the buyer is recognised: their name, and a platform handle made from it."""
    name = display_name.lower()
    return [(IdentityKind.NAME, name), (IdentityKind.PLATFORM, re.sub(r"[^a-z0-9]", "", name))]


def _resolve(payload: dict[str, object], ids: Ids) -> dict[str, object]:
    """Swap world keys for database ids, e.g. {"deal_key": "x"} becomes {"deal_id": 7}."""
    resolved: dict[str, object] = {}
    for field, value in payload.items():
        if field in KEY_FIELDS:
            new_field, table = KEY_FIELDS[field]
            try:
                if isinstance(value, list):
                    resolved[new_field] = [ids[table][key] for key in value]
                else:
                    resolved[new_field] = ids[table][value]
            except KeyError as missing:
                raise SeedError(f"No {table} with key {missing} (in {field}).") from None
        elif field.endswith(("_key", "_keys")):
            raise SeedError(f"Don't know how to resolve payload field {field!r}.")
        else:
            resolved[field] = value
    return resolved
