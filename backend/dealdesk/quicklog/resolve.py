"""Matching a parsed quick-log entry to real rows: `@buyer`, `#deal` and `camp:` (SPEC F0.3).

Each reference comes back as a `Match` the preview can show:
- found: exactly one row fits;
- ambiguous: several fit, so the broker picks one (the candidates are listed);
- new (buyers only): nobody fits, so saving offers to create the buyer;
- not found (deals and campaigns): nothing fits; close spellings are suggested.
"""

import difflib
import re
from dataclasses import dataclass, field
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.models import Buyer, BuyerIdentity, Campaign, Deal
from dealdesk.models.buyer import IdentityKind
from dealdesk.quicklog.parser import Parsed

MAX_CANDIDATES = 8


class Status(StrEnum):
    FOUND = "found"
    AMBIGUOUS = "ambiguous"
    NEW = "new"
    NOT_FOUND = "not_found"


@dataclass
class Candidate:
    id: int
    label: str  # what the broker sees, e.g. "Ava Lindqvist"
    handle: str  # what to type to pick it, e.g. "avalindqvist"


@dataclass
class Match:
    typed: str
    status: Status
    id: int | None = None  # set when found
    label: str | None = None
    candidates: list[Candidate] = field(default_factory=list)  # to pick from, or suggestions


@dataclass
class Resolved:
    parsed: Parsed
    buyer: Match | None
    deal: Match | None
    campaign: Match | None
    problems: list[str]  # what stops saving, beyond the parser's own problems

    @property
    def creates_buyer(self) -> bool:
        return self.buyer is not None and self.buyer.status is Status.NEW

    @property
    def ok(self) -> bool:
        return self.parsed.ok and not self.problems


def resolve(session: Session, parsed: Parsed) -> Resolved:
    buyer = _buyer(session, parsed.buyer) if parsed.buyer else None
    deal = _deal(session, parsed.deal) if parsed.deal else None
    campaign = None
    problems: list[str] = []

    if buyer and buyer.status is Status.AMBIGUOUS:
        problems.append(f"@{buyer.typed} could be {len(buyer.candidates)} buyers: pick one.")
    if deal and deal.status is Status.AMBIGUOUS:
        problems.append(f"#{deal.typed} could be {len(deal.candidates)} deals: pick one.")
    if deal and deal.status is Status.NOT_FOUND:
        problems.append(f"There's no deal #{deal.typed}.")
    if parsed.campaign:
        if deal is None or deal.id is None:
            problems.append("camp: needs a #deal, because campaigns belong to a deal.")
        else:
            campaign = _campaign(session, deal.id, parsed.campaign)
            if campaign.status is not Status.FOUND:
                problems.append(f"#{deal.typed} has no campaign camp:{campaign.typed}.")
    return Resolved(parsed, buyer, deal, campaign, problems)


# --- buyers ----------------------------------------------------------------------------------


def _buyer(session: Session, typed: str) -> Match:
    """Exact handle, else one buyer whose handle or a name word starts with what was typed."""
    people: dict[int, Candidate] = {}
    words: dict[int, list[str]] = {}  # handle and name words, per buyer
    rows = session.execute(
        select(Buyer.id, Buyer.display_name, BuyerIdentity.kind, BuyerIdentity.value_normalised)
        .join(BuyerIdentity, BuyerIdentity.buyer_id == Buyer.id)
        .where(
            Buyer.merged_into_id.is_(None),
            BuyerIdentity.kind.in_([IdentityKind.PLATFORM, IdentityKind.NAME]),
        )
        .order_by(Buyer.display_name, Buyer.id)
    ).all()
    for buyer_id, name, kind, value in rows:
        person = people.setdefault(buyer_id, Candidate(buyer_id, name, handle=""))
        if kind is IdentityKind.PLATFORM:
            person.handle = value
            words.setdefault(buyer_id, []).append(value)
        else:
            words.setdefault(buyer_id, []).extend(value.split())

    exact = [p for p in people.values() if p.handle == typed]
    if len(exact) == 1:
        return _found(typed, exact[0])
    fits = exact or [p for p in people.values() if any(w.startswith(typed) for w in words[p.id])]
    if len(fits) == 1:
        return _found(typed, fits[0])
    if fits:
        return Match(typed, Status.AMBIGUOUS, candidates=fits[:MAX_CANDIDATES])
    handles = {p.handle: p for p in people.values() if p.handle}
    return Match(typed, Status.NEW, candidates=_close(typed, handles))


# --- deals and campaigns ---------------------------------------------------------------------


def _deal(session: Session, typed: str) -> Match:
    """Exact slug or alias, else the one deal whose slug starts with what was typed."""
    deals = session.scalars(select(Deal).order_by(Deal.name)).all()
    choices = {d.slug: Candidate(d.id, d.name, d.slug) for d in deals}
    exact = [choices[d.slug] for d in deals if typed == d.slug or typed in (d.aliases or [])]
    return _pick(typed, exact, choices)


def _campaign(session: Session, deal_id: int, typed: str) -> Match:
    """A campaign on the deal, named by its name as a slug, e.g. camp:listing-v2."""
    campaigns = session.scalars(
        select(Campaign).where(Campaign.deal_id == deal_id).order_by(Campaign.started_at)
    ).all()
    choices = {slugify(c.name): Candidate(c.id, c.name, slugify(c.name)) for c in campaigns}
    exact = [choices[typed]] if typed in choices else []
    return _pick(typed, exact, choices)


def _pick(typed: str, exact: list[Candidate], choices: dict[str, Candidate]) -> Match:
    if len(exact) == 1:
        return _found(typed, exact[0])
    fits = exact or [c for slug, c in choices.items() if slug.startswith(typed)]
    if len(fits) == 1:
        return _found(typed, fits[0])
    if fits:
        return Match(typed, Status.AMBIGUOUS, candidates=fits[:MAX_CANDIDATES])
    return Match(typed, Status.NOT_FOUND, candidates=_close(typed, choices))


# --- helpers ---------------------------------------------------------------------------------


def _found(typed: str, candidate: Candidate) -> Match:
    return Match(typed, Status.FOUND, id=candidate.id, label=candidate.label)


def _close(typed: str, choices: dict[str, Candidate]) -> list[Candidate]:
    """Likely typos: the closest spellings, best first (difflib's similarity ratio)."""
    close = difflib.get_close_matches(typed, list(choices), n=3, cutoff=0.6)
    return [choices[key] for key in close]


def slugify(name: str) -> str:
    """A campaign name as typed after camp:, e.g. "Listing v2" -> "listing-v2"."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
