"""Next steps (SPEC F2): turn the rules' triggers into steps a broker can act on.

`sync` is the only code that creates rule steps or closes them on its own. It runs after
every Advance, and before steps are read, so a reply logged with quick-log clears its R1 step
straight away. It reads everything and writes only what changed, so running it twice in a
row does nothing the second time.

For each trigger, keyed by rule + deal + buyer:
- No open step: propose one, unless the broker already closed one (done or dismissed) for
  the same thing and nothing new has happened since. "Something new" means the trigger lists
  evidence the closed step didn't: a second unanswered message, a newly overdue item.
  Steps the system resolved never block: the situation went away and has come back.
- An open step: refresh its wording, draft and evidence (the hours keep growing), and wake
  it if it was snoozed until a date that has passed.

Open steps with no trigger any more close on their own: an accepted step is done (the
broker said they'd do it, and the data shows it happened); a proposed or snoozed one is
resolved, so the accept rate only counts what brokers actually decided.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from dealdesk.clock import get_clock
from dealdesk.models import Broker, Buyer, Deal, NextStep, Seller
from dealdesk.models.next_steps import StepStatus
from dealdesk.rules.load import load_snapshot
from dealdesk.rules.v1 import RULES_VERSION, Trigger, evaluate
from dealdesk.templates import render

OPEN = frozenset({StepStatus.PROPOSED, StepStatus.ACCEPTED, StepStatus.SNOOZED})
CLOSED_BY_BROKER = frozenset({StepStatus.DONE, StepStatus.DISMISSED})

type Key = tuple[str, int, int | None]  # rule id, deal id, buyer id


def sync(session: Session) -> Counter[str]:
    """Bring the steps in line with the rules at the current sim time. Doesn't commit.

    Returns how many steps were created, refreshed, woken, resolved and done.
    """
    # Locking the clock row means one sync at a time, and none while an advance is moving
    # the clock: two syncs at once would both try to create the same step.
    now = get_clock(session, for_update=True).sim_now
    triggers = evaluate(load_snapshot(session, now))
    names = Names(session, triggers)

    steps = session.scalars(select(NextStep).order_by(NextStep.id)).all()
    open_steps: dict[Key, NextStep] = {_key(s): s for s in steps if s.status in OPEN}
    last_closed: dict[Key, NextStep] = {}
    for s in steps:
        if s.status in CLOSED_BY_BROKER:
            last_closed[_key(s)] = s  # ordered by id, so the latest wins

    counts: Counter[str] = Counter()
    for trigger in triggers:
        key: Key = (trigger.rule_id.value, trigger.deal_id, trigger.buyer_id)
        rendered = render(trigger.rule_id, names.context(trigger))
        evidence = [{"kind": e.kind, "id": e.id} for e in trigger.evidence]
        step = open_steps.pop(key, None)

        if step is None:
            closed = last_closed.get(key)
            if closed is not None and not _has_new_evidence(evidence, closed.evidence_json):
                continue
            session.add(
                NextStep(
                    rule_id=trigger.rule_id,
                    rules_version=RULES_VERSION,
                    deal_id=trigger.deal_id,
                    buyer_id=trigger.buyer_id,
                    wording=rendered.wording,
                    draft=rendered.draft,
                    evidence_json=evidence,
                    status=StepStatus.PROPOSED,
                    created_at=now,
                )
            )
            counts["created"] += 1
            continue

        if step.status is StepStatus.SNOOZED and step.snooze_until <= now:
            _set_status(step, StepStatus.PROPOSED, now)
            counts["woken"] += 1
        fresh = (RULES_VERSION, rendered.wording, rendered.draft, evidence)
        if (step.rules_version, step.wording, step.draft, step.evidence_json) != fresh:
            step.rules_version, step.wording, step.draft, step.evidence_json = fresh
            counts["refreshed"] += 1

    for step in open_steps.values():  # their triggers stopped firing
        if step.status is StepStatus.ACCEPTED:
            _set_status(step, StepStatus.DONE, now)
            counts["done"] += 1
        else:
            _set_status(step, StepStatus.RESOLVED, now)
            counts["resolved"] += 1

    session.flush()
    return counts


def _key(step: NextStep) -> Key:
    return (step.rule_id.value, step.deal_id, step.buyer_id)


def _has_new_evidence(evidence: Sequence[dict], before: Sequence[dict]) -> bool:
    seen = {(e["kind"], e["id"]) for e in before}
    return any((e["kind"], e["id"]) not in seen for e in evidence)


def _set_status(step: NextStep, status: StepStatus, now: datetime) -> None:
    step.status = status
    step.snooze_until = None
    step.status_changed_at = now


class Names:
    """The names templates need, loaded once for a batch of triggers (also used by digest.py)."""

    def __init__(self, session: Session, triggers: Iterable[Trigger]) -> None:
        triggers = list(triggers)
        deal_ids = {t.deal_id for t in triggers} | {
            d for t in triggers for d in t.params.get("deal_ids", [])
        }
        buyer_ids = {t.buyer_id for t in triggers if t.buyer_id is not None}
        self.deals = {
            deal.id: (deal.name, owner.name)
            for deal, owner in session.execute(
                select(Deal, Broker)
                .join(Broker, Deal.owner_broker_id == Broker.id)
                .where(Deal.id.in_(deal_ids))
            ).all()
        }
        self.buyers = dict(
            session.execute(
                select(Buyer.id, Buyer.display_name).where(Buyer.id.in_(buyer_ids))
            ).all()
        )
        self.sellers: dict[int, str] = {}
        for deal_id, name in session.execute(
            select(Seller.deal_id, Seller.name)
            .where(Seller.deal_id.in_(deal_ids))
            .order_by(Seller.id)
        ).all():
            self.sellers.setdefault(deal_id, name)  # the first seller listed on the deal

    def context(self, trigger: Trigger) -> dict:
        """The template's names: the trigger's params, plus who and what they're about."""
        deal, broker = self.deals[trigger.deal_id]
        return {
            **trigger.params,
            "deal": deal,
            "broker": broker,  # the deal's owner, who signs the draft
            "buyer": self.buyers.get(trigger.buyer_id) if trigger.buyer_id else None,
            "seller": self.sellers.get(trigger.deal_id),
            "deal_names": [self.deals[d][0] for d in trigger.params.get("deal_ids", [])],
        }
