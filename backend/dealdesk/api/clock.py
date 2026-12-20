"""Sim clock API: read the current sim time and advance to a later week (SPEC F0.2)."""

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from dealdesk import clock as sim_clock
from dealdesk.db import SessionDep
from dealdesk.models import SimClock

router = APIRouter(prefix="/clock", tags=["clock"])


class ClockOut(BaseModel):
    current_week: int  # the last week that has fully happened
    sim_now: datetime  # the current sim time: 00:00 on the Monday after current_week


class AdvanceIn(BaseModel):
    week: int = Field(ge=1, description="Advance until this week has fully happened.")


def _out(clock: SimClock) -> ClockOut:
    return ClockOut(current_week=clock.current_week, sim_now=clock.sim_now)


@router.get("")
def read_clock(session: SessionDep) -> ClockOut:
    return _out(sim_clock.get_clock(session))


@router.post("/advance")
def advance_clock(body: AdvanceIn, session: SessionDep) -> ClockOut:
    try:
        clock = sim_clock.advance_to(session, body.week)
    except sim_clock.ClockError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    session.commit()
    return _out(clock)
