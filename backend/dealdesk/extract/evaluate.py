"""Scoring an extractor against the golden scenarios (SPEC §9).

For each scenario, the extractor's proposals are paired with the expected items. A pair needs
the same message, the same kind, and every field the expectation lists. Pairing is one to one,
so two questions expected in one email need two proposals. Then:

- a paired proposal is a hit;
- an unpaired proposal is a false positive: the broker would see something that isn't there;
- an unpaired expectation is a miss.

A proposal with the right kind on the right message but a wrong field ("valuation" for a
customer-concentration pass) is a false positive *and* a miss: the broker would have to fix it.
It's marked as a wrong field, so the report can tell it apart from inventing an item.

Proposals sent to review count like any other: the broker still has to read them. The report
says how many went to review.

Precision (hits / proposals) is the number with a bar: 0.9 on chats and on emails. Recall
(hits / expected) is reported with no target: what the rules miss, the broker logs by hand.
"""

import time
from dataclasses import dataclass, field
from typing import Literal

from dealdesk.extract.golden import Expected, Scenario
from dealdesk.extract.items import Extractor, ItemKind, ProposedItem

PRECISION_BAR = 0.9

Status = Literal["hit", "false_positive", "miss"]


@dataclass(frozen=True)
class Outcome:
    scenario: str
    line_ref: str
    kind: ItemKind
    status: Status
    proposed: ProposedItem | None = None
    expected: Expected | None = None
    wrong_field: bool = False  # right kind and message, a field doesn't match


@dataclass
class Tally:
    hits: int = 0
    false_positives: int = 0
    misses: int = 0
    to_review: int = 0  # proposals sent to review, among hits and false positives

    def add(self, outcome: Outcome) -> None:
        if outcome.status == "hit":
            self.hits += 1
        elif outcome.status == "false_positive":
            self.false_positives += 1
        else:
            self.misses += 1
        if outcome.proposed is not None and outcome.proposed.needs_review:
            self.to_review += 1

    @property
    def proposed(self) -> int:
        return self.hits + self.false_positives

    @property
    def expected(self) -> int:
        return self.hits + self.misses

    @property
    def precision(self) -> float | None:  # None: nothing proposed, so nothing to be wrong
        return self.hits / self.proposed if self.proposed else None

    @property
    def recall(self) -> float | None:  # None: nothing expected
        return self.hits / self.expected if self.expected else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p and r else None


@dataclass
class Result:
    """One extractor over one set of scenarios."""

    extractor: str  # name and version, e.g. "rules_extractor.v2"
    set_name: str  # "dev" | "held_out"
    scenarios: int = 0
    outcomes: list[Outcome] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)  # extraction time per scenario
    channel_of: dict[str, str] = field(default_factory=dict)  # scenario name → chat | email

    def tally(self, *, channel: str | None = None, kind: ItemKind | None = None) -> Tally:
        tally = Tally()
        for outcome in self.outcomes:
            if kind is not None and outcome.kind != kind:
                continue
            if channel is not None and self.channel_of[outcome.scenario] != channel:
                continue
            tally.add(outcome)
        return tally

    def channels(self) -> list[str]:
        return sorted(set(self.channel_of.values()))


def evaluate(extractor: Extractor, scenarios: list[Scenario], set_name: str) -> Result:
    result = Result(extractor=extractor.version, set_name=set_name, scenarios=len(scenarios))
    for scenario in scenarios:
        started = time.perf_counter()  # a stopwatch, not the sim clock: real elapsed time
        proposed = extractor.extract(scenario.messages, scenario.ctx)
        result.seconds.append(time.perf_counter() - started)
        result.channel_of[scenario.name] = scenario.channel
        result.outcomes.extend(score(scenario, proposed))
    return result


def score(scenario: Scenario, proposed: list[ProposedItem]) -> list[Outcome]:
    """Pair proposals with expectations, one to one, in message order."""
    unused = list(proposed)
    outcomes: list[Outcome] = []
    missed: list[Expected] = []
    for expected in scenario.expected:
        found = next((p for p in unused if matches(p, expected)), None)
        if found is None:
            missed.append(expected)
            continue
        unused.remove(found)
        outcomes.append(_outcome(scenario, "hit", found, expected))
    near = {(e.line_ref, e.kind) for e in missed}
    for item in unused:
        wrong = (item.line_ref, item.kind) in near
        outcomes.append(_outcome(scenario, "false_positive", item, None, wrong_field=wrong))
    for expected in missed:
        wrong = any((p.line_ref, p.kind) == (expected.line_ref, expected.kind) for p in unused)
        outcomes.append(_outcome(scenario, "miss", None, expected, wrong_field=wrong))
    return outcomes


def matches(item: ProposedItem, expected: Expected) -> bool:
    if (item.line_ref, item.kind) != (expected.line_ref, expected.kind):
        return False
    return all(_same(item.payload.get(k), v) for k, v in expected.fields.items())


def _same(got: object, want: object) -> bool:
    # 450000 and 450000.0 are the same amount; everything else compares as written.
    if isinstance(got, int | float) and isinstance(want, int | float):
        return float(got) == float(want)
    return got == want


def _outcome(
    scenario: Scenario,
    status: Status,
    proposed: ProposedItem | None,
    expected: Expected | None,
    *,
    wrong_field: bool = False,
) -> Outcome:
    source = proposed or expected
    assert source is not None
    return Outcome(
        scenario=scenario.name,
        line_ref=source.line_ref,
        kind=source.kind,
        status=status,
        proposed=proposed,
        expected=expected,
        wrong_field=wrong_field,
    )


# --- the report ------------------------------------------------------------------------------


def render(results: list[Result], *, details_for: frozenset[str] = frozenset({"dev"})) -> str:
    """A Markdown report. Item details (quotes, lines) only for the sets in `details_for`:
    the held-out set is reported as numbers only, so reading the report can't tune to it."""
    lines = ["# Extractor evaluation", ""]
    for result in results:
        lines += _section(result, details=result.set_name in details_for)
    return "\n".join(lines).rstrip() + "\n"


def _section(result: Result, *, details: bool) -> list[str]:
    mean_ms = 1000 * sum(result.seconds) / len(result.seconds) if result.seconds else 0.0
    out = [
        f"## {result.extractor} on the {result.set_name} set",
        "",
        f"{result.scenarios} scenarios. Mean extraction time {mean_ms:.1f} ms per scenario.",
        "",
    ]
    if not result.scenarios:
        return [*out, "No scenarios in this set yet.", ""]
    out += [
        "| | proposed | expected | hits | precision | recall | F1 | to review |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for channel in result.channels():
        out.append(_row(channel, result.tally(channel=channel), bar=True))
    out.append(_row("**all**", result.tally()))
    out += ["", "By kind:", ""]
    out += [
        "| kind | proposed | expected | hits | precision | recall | F1 | to review |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for kind in ItemKind:
        tally = result.tally(kind=kind)
        if tally.proposed or tally.expected:
            out.append(_row(kind.value, tally))
    out.append("")
    if details:
        out += _details(result)
    return out


def _row(name: str, t: Tally, *, bar: bool = False) -> str:
    precision = _num(t.precision)
    if bar and t.precision is not None and t.precision < PRECISION_BAR:
        precision += " (below 0.9)"
    cells = [name, t.proposed, t.expected, t.hits, precision, _num(t.recall), _num(t.f1)]
    return "| " + " | ".join(str(c) for c in [*cells, t.to_review]) + " |"


def _num(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def _details(result: Result) -> list[str]:
    wrong = [o for o in result.outcomes if o.status != "hit"]
    if not wrong:
        return ["Nothing wrong or missed.", ""]
    out = ["Wrong and missed:", ""]
    for o in wrong:
        where = f"{o.scenario}, {o.line_ref}"
        if o.status == "false_positive" and o.proposed is not None:
            label = "wrong field" if o.wrong_field else "false positive"
            quote = o.proposed.matched_text.replace("\n", " ")
            out.append(f"- **{label}**: {where}: {o.kind.value} {o.proposed.payload} «{quote}»")
        elif o.expected is not None:
            label = "missed (a wrong field was proposed)" if o.wrong_field else "missed"
            note = f": {o.expected.note}" if o.expected.note else ""
            out.append(f"- **{label}**: {where}: {o.kind.value} {o.expected.fields}{note}")
    return [*out, ""]
