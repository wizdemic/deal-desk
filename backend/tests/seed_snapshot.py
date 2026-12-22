"""Build rules snapshots straight from a seed World's script, as if released up to `now`.

Lets rule tests check the storylines across many seeds without a database. Ids are
positions: deals and buyers by their index in the world, events and other rows by the
script item's index.
"""

from datetime import datetime

from dealdesk.clock import week_start
from dealdesk.models.core import DealStage
from dealdesk.models.events import Direction, EventType, PassReason
from dealdesk.models.seller import ChecklistStatus
from dealdesk.models.simulation import TimelineKind
from dealdesk.rules.v1 import (
    DealState,
    RequestedItem,
    RuleEvent,
    SentTouch,
    Snapshot,
    Wanter,
)
from dealdesk.seed import catalog
from dealdesk.seed.world import World


def snapshot_at(world: World, now: datetime) -> Snapshot:
    deal_ids = {d.key: i for i, d in enumerate(world.deals)}
    buyer_ids = {b.key: i for i, b in enumerate(world.buyers)}
    broker_ids = {b.key: i for i, b in enumerate(world.brokers)}
    labels = {
        (d.key, key): label
        for d in world.deals
        for key, label in catalog.CHECKLISTS[d.business_model]
    }
    stage = {d.key: d.stage for d in world.deals}
    live_since: dict[str, datetime | None] = {d.key: None for d in world.deals}
    checklist: dict[tuple[str, str], tuple[ChecklistStatus, datetime, int]] = {}
    wanted: dict[tuple[str, str], list[str]] = {}  # checklist item -> buyer keys waiting on it
    events: list[RuleEvent] = []
    sent: list[SentTouch] = []

    for n, item in enumerate(world.script):
        if item.release_at >= now:
            break  # the script is sorted by release time
        p = item.payload
        if item.kind is TimelineKind.EVENT:
            if p["deal_key"] is None:
                continue
            details = p.get("details") or {}
            events.append(
                RuleEvent(
                    id=n,
                    at=datetime.fromisoformat(p["occurred_at"]),
                    deal_id=deal_ids[p["deal_key"]],
                    buyer_id=buyer_ids.get(p.get("buyer_key")),
                    broker_id=broker_ids[p["broker_key"]],
                    type=EventType(p["type"]),
                    direction=Direction(p["direction"]) if p.get("direction") else None,
                    pass_reason=PassReason(p["pass_reason"]) if p.get("pass_reason") else None,
                    note=p.get("note"),
                    topic=details.get("topic"),
                )
            )
        elif item.kind is TimelineKind.CAMPAIGN_START:
            if p["type"] == "listing_copy" and live_since[p["deal_key"]] is None:
                live_since[p["deal_key"]] = item.release_at
            for buyer_key in p.get("recipient_buyer_keys", []):
                sent.append(
                    SentTouch(n, item.release_at, deal_ids[p["deal_key"]], buyer_ids[buyer_key])
                )
        elif item.kind is TimelineKind.STAGE_CHANGE:
            stage[p["deal_key"]] = DealStage(p["to_stage"])
            if p["to_stage"] == "live":
                live_since[p["deal_key"]] = item.release_at
        elif item.kind is TimelineKind.CHECKLIST_UPDATE:
            key = (p["deal_key"], p["key"])
            status = ChecklistStatus(p["status"])
            if key not in checklist or status.rank > checklist[key][0].rank:
                checklist[key] = (status, item.release_at, checklist.get(key, (None, None, n))[2])
                if status is ChecklistStatus.REQUESTED:
                    wanted.setdefault(key, []).extend(p.get("for_buyer_keys", []))

    return Snapshot(
        now=now,
        deals=[DealState(deal_ids[d.key], stage[d.key], live_since[d.key]) for d in world.deals],
        events=events,
        requested_items=[
            RequestedItem(
                n,
                deal_ids[deal_key],
                labels[(deal_key, key)],
                at,
                wanted_by=_wanters(world, buyer_ids, wanted.get((deal_key, key), [])),
            )
            for (deal_key, key), (status, at, n) in checklist.items()
            if status is ChecklistStatus.REQUESTED
        ],
        sent_touches=sent,
    )


def _wanters(world: World, buyer_ids: dict[str, int], keys: list[str]) -> tuple[Wanter, ...]:
    """Buyers by position, as the database orders them by id."""
    return tuple(
        Wanter(buyer_ids[k], world.buyers[buyer_ids[k]].display_name)
        for k in sorted(set(keys), key=buyer_ids.__getitem__)
    )


def end_of_week(week: int) -> datetime:
    """`now` right after advancing to `week`."""
    return week_start(week + 1)
