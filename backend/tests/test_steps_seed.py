"""Next steps on the seed, through the database: the loader reads what the script says, and
eight weeks of advancing produce the steps the storylines call for (step 6c)."""

from collections import Counter

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.models import Buyer, Deal, NextStep
from dealdesk.models.next_steps import RuleId, StepStatus
from dealdesk.rules.load import load_snapshot
from dealdesk.rules.v1 import Trigger, evaluate
from dealdesk.seed.load import load_world
from dealdesk.seed.storylines import default_storylines
from dealdesk.seed.world import World, build_world
from dealdesk.simulation import advance_week
from tests.seed_snapshot import end_of_week, snapshot_at


@pytest.fixture
def world(db: Session) -> World:
    world = build_world(seed=42, storylines=default_storylines())
    load_world(db, world)
    return world


def comparable(triggers: list[Trigger], deal_index: dict[int, int], buyer_index: dict[int, int]):
    """Triggers with database ids turned into world positions, and evidence reduced to its
    kinds: the two snapshots number events differently, but must agree on everything else."""
    out = []
    for t in triggers:
        params = dict(t.params)
        if "deal_ids" in params:
            params["deal_ids"] = [deal_index[d] for d in params["deal_ids"]]
        out.append(
            (
                t.rule_id,
                deal_index[t.deal_id],
                buyer_index.get(t.buyer_id),
                tuple(e.kind for e in t.evidence),
                repr(sorted(params.items())),
            )
        )
    return sorted(out)


def test_the_database_snapshot_matches_the_script_every_week(db, world):
    # Rows were inserted in the world's order, so ids sort the same way as positions.
    deal_ids = db.scalars(select(Deal.id).order_by(Deal.id)).all()
    buyer_ids = db.scalars(select(Buyer.id).order_by(Buyer.id)).all()
    by_db = ({d: i for i, d in enumerate(deal_ids)}, {b: i for i, b in enumerate(buyer_ids)})
    by_script = ({i: i for i in range(len(deal_ids))}, {i: i for i in range(len(buyer_ids))})

    for week in range(1, 9):
        advance_week(db, week)
        now = end_of_week(week)
        from_db = evaluate(load_snapshot(db, now))
        from_script = evaluate(snapshot_at(world, now))
        assert from_db, f"week {week}: no triggers at all"
        assert comparable(from_db, *by_db) == comparable(from_script, *by_script), week


def test_eight_weeks_of_steps(db, world):
    created = Counter()
    for week in range(1, 9):
        result = advance_week(db, week)
        created[week] = result.steps["created"]
        if week > 1:
            assert result.steps["created"] < created[1]  # dedupe: not everything again

    steps = db.scalars(select(NextStep)).all()
    assert {s.rule_id for s in steps} == {RuleId.R1, RuleId.R3, RuleId.R5, RuleId.R7, RuleId.R8}
    assert all(s.wording and s.rules_version == "rules.v1" for s in steps)
    assert all(s.draft for s in steps if s.rule_id in (RuleId.R1, RuleId.R3, RuleId.R5))

    # Open steps are exactly what the rules say right now.
    open_keys = Counter(
        (s.rule_id, s.deal_id, s.buyer_id) for s in steps if s.status is StepStatus.PROPOSED
    )
    now_keys = Counter(
        (t.rule_id, t.deal_id, t.buyer_id) for t in evaluate(load_snapshot(db, end_of_week(8)))
    )
    assert open_keys == now_keys

    # The email blast crowds buyers in week 3 only: those warnings resolved a week later.
    r8 = [s for s in steps if s.rule_id is RuleId.R8]
    assert r8 and all(s.status is StepStatus.RESOLVED for s in r8)
