"""The sim clock: week arithmetic, starting state, and moving only forward (SPEC F0.2)."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from dealdesk.clock import (
    SIM_START,
    ClockError,
    advance_to,
    get_clock,
    sim_now,
    week_of,
    week_start,
)

TICK = timedelta(microseconds=1)  # the smallest step, for testing exact week boundaries


def test_week_one_starts_at_sim_start() -> None:
    assert week_start(1) == SIM_START
    assert week_start(3) == SIM_START + timedelta(days=14)


@pytest.mark.parametrize(
    ("moment", "week"),
    [
        (SIM_START - TICK, 0),  # before the simulation
        (SIM_START, 1),  # the first instant of week 1
        (week_start(2) - TICK, 1),  # the last instant of week 1
        (week_start(2), 2),  # the first instant of week 2
    ],
)
def test_week_of_respects_boundaries(moment: datetime, week: int) -> None:
    assert week_of(moment) == week


def test_clock_starts_at_week_zero(db: Session) -> None:
    clock = get_clock(db)

    assert clock.current_week == 0
    assert sim_now(db) == SIM_START


def test_advancing_completes_the_week_and_moves_now_to_the_next_monday(db: Session) -> None:
    advance_to(db, 3)

    clock = get_clock(db)
    assert clock.current_week == 3
    assert sim_now(db) == week_start(4)
    assert week_of(sim_now(db)) == 4  # anything logged now counts towards week 4


def test_advancing_one_week_at_a_time(db: Session) -> None:
    advance_to(db, 1)
    advance_to(db, 2)

    assert get_clock(db).current_week == 2


@pytest.mark.parametrize("target", [2, 1, 0])
def test_clock_never_goes_back_or_repeats_a_week(db: Session, target: int) -> None:
    advance_to(db, 2)

    with pytest.raises(ClockError, match="only moves forward"):
        advance_to(db, target)

    assert get_clock(db).current_week == 2  # unchanged by the refused move
