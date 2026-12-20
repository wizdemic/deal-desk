"""Brokers API, and who is acting: the broker switcher until login exists (SPEC F0.1).

Until slice 3 adds login, the frontend says which broker it's acting as with an
`X-Broker-Id` header. Endpoints that need the acting broker depend on `CurrentBroker`;
when login arrives, only `current_broker` changes (it will read the session cookie).
Everything stays visible firm-wide either way: the acting broker sets defaults, such as
"my deals", and is recorded as the author of what they log.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from dealdesk.db import SessionDep
from dealdesk.models import Broker

router = APIRouter(prefix="/brokers", tags=["brokers"])


class BrokerOut(BaseModel):
    id: int
    name: str
    email: str


def current_broker(
    session: SessionDep, x_broker_id: Annotated[int | None, Header()] = None
) -> Broker:
    """The broker this request acts as, from the X-Broker-Id header."""
    if x_broker_id is None:
        raise HTTPException(status_code=401, detail="Pick a broker: send an X-Broker-Id header.")
    broker = session.get(Broker, x_broker_id)
    if broker is None:
        raise HTTPException(status_code=401, detail=f"There is no broker with id {x_broker_id}.")
    return broker


CurrentBroker = Annotated[Broker, Depends(current_broker)]


def _out(broker: Broker) -> BrokerOut:
    return BrokerOut(id=broker.id, name=broker.name, email=broker.email)


@router.get("")
def list_brokers(session: SessionDep) -> list[BrokerOut]:
    """Everyone in the firm, in the order they were added (you first, in the seed)."""
    return [_out(b) for b in session.scalars(select(Broker).order_by(Broker.id))]


@router.get("/me")
def read_me(broker: CurrentBroker) -> BrokerOut:
    """The acting broker: lets the frontend check its saved choice still exists."""
    return _out(broker)
