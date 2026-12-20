"""Buyers API: the firm's buyers, for pickers such as a campaign's recipients (SPEC F1).

Merged-away records are left out: they live on only so a merge can be undone (SPEC F0.7).
The list is unpaginated; the seed has 60 buyers. Search and paging come when it outgrows that.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from dealdesk.db import SessionDep
from dealdesk.models import Buyer

router = APIRouter(prefix="/buyers", tags=["buyers"])


class BuyerOut(BaseModel):
    id: int
    name: str
    company: str | None


@router.get("")
def list_buyers(session: SessionDep) -> list[BuyerOut]:
    """Every buyer that hasn't been merged into another, by name."""
    buyers = session.scalars(
        select(Buyer).where(Buyer.merged_into_id.is_(None)).order_by(Buyer.display_name, Buyer.id)
    ).all()
    return [BuyerOut(id=b.id, name=b.display_name, company=b.company) for b in buyers]
