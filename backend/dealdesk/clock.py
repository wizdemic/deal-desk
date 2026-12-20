"""The simulated clock: the only source of "now" in Dealdesk (SPEC F0.2).

Sim week N runs from week_start(N) up to, but not including, week_start(N + 1).

`current_week` is the last week that has fully happened. After advancing to week N, "now" is
00:00 on the Monday that starts week N + 1: week N is complete, its digest can be generated,
and anything logged from then on counts towards week N + 1. At week 0, nothing has happened yet.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from dealdesk.models import SimClock

SIM_START = datetime(2027, 1, 4, tzinfo=UTC)  # Monday 00:00 UTC, the start of sim week 1
WEEK = timedelta(days=7)


class ClockError(ValueError):
    """The clock was asked to do something impossible, such as go backwards."""


def week_start(week: int) -> datetime:
    """When sim week `week` begins. Week 1 begins at SIM_START."""
    return SIM_START + (week - 1) * WEEK


def week_of(moment: datetime) -> int:
    """Which sim week a moment falls in. Anything before SIM_START is week 0."""
    if moment < SIM_START:
        return 0
    return (moment - SIM_START) // WEEK + 1


def get_clock(session: Session, *, for_update: bool = False) -> SimClock:
    """The clock's single row, created at week 0 the first time it's needed."""
    clock = session.get(SimClock, 1, with_for_update=for_update)
    if clock is None:
        clock = SimClock(id=1, current_week=0, sim_now=SIM_START)
        session.add(clock)
        session.flush()
    return clock


def sim_now(session: Session) -> datetime:
    """The current sim time. Use this everywhere instead of datetime.now()."""
    return get_clock(session).sim_now


def advance_to(session: Session, week: int) -> SimClock:
    """Move the clock forward so that `week` has fully happened. It never goes backwards."""
    clock = get_clock(session, for_update=True)
    if week <= clock.current_week:
        raise ClockError(
            f"The clock is at week {clock.current_week} and can't move to week {week}: "
            "it only moves forward."
        )
    clock.current_week = week
    clock.sim_now = week_start(week + 1)
    session.flush()
    return clock
