"""Wording and drafts for next steps, rendered from Jinja templates (SPEC F0.9, F2).

Every sentence Dealdesk shows about a step comes from a template file in this folder; there is
no generated prose. Each rule has a one-line **wording** (wording/r1.j2: what's going on) and,
when the step is to send something, a **draft** (drafts/r1.j2) the broker edits and sends from
their own channel (principle 1). R7 and R8 have no draft: R7 links to the tracker, and R8 is a
warning not to send anything.

Templates get the trigger's params plus names (see `context` in dealdesk/steps.py).

The environment is sandboxed now, although these files are ours, because "my voice" will let
brokers edit their own drafts: a sandboxed template can't reach Python internals. Undefined
names are errors rather than blanks, so a typo in a template fails a test instead of sending
"Hi ," to a buyer. Output is plain text, escaped by React when shown, so autoescape is off.
"""

from dataclasses import dataclass
from pathlib import Path

from jinja2 import FileSystemLoader, StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from dealdesk.models.next_steps import RuleId

HERE = Path(__file__).parent

# Rules whose step is "send this message". The rest are wording only.
HAS_DRAFT = frozenset({RuleId.R1, RuleId.R3, RuleId.R5})

# How pass reasons read in a sentence; the same words as the frontend's format.ts.
PASS_REASONS = {
    "valuation": "valuation",
    "financials_unverified": "financials unverified",
    "customer_concentration": "customer concentration",
    "supplier_dependence": "supplier dependence",
    "owner_dependence": "owner dependence",
    "declining_trend": "declining trend",
    "model_or_niche_fit": "model or niche fit",
    "deal_size": "deal size",
    "timing": "timing",
    "other": "other",
}


@dataclass(frozen=True)
class Rendered:
    wording: str
    draft: str | None


def render(rule_id: RuleId, context: dict) -> Rendered:
    """The wording and, for rules that suggest a message, the draft."""
    key = rule_id.value.lower()
    wording = _env.get_template(f"wording/{key}.j2").render(context)
    draft = None
    if rule_id in HAS_DRAFT:
        draft = _env.get_template(f"drafts/{key}.j2").render(context).strip()
    return Rendered(wording=" ".join(wording.split()), draft=draft)


# --- filters the templates use ------------------------------------------------------------------


def ago(hours: int) -> str:
    """'52 hours ago' for up to three days, then whole days: '4 days ago'."""
    if hours < 72:
        return f"{hours} hours ago"
    return f"{hours // 24} days ago"


def days(n: int) -> str:
    return "1 day" if n == 1 else f"{n} days"


def first_name(name: str) -> str:
    return name.split()[0] if name.split() else name


def quote(text: str) -> str:
    """Quote a message the way email does: '> ' before every line."""
    return "\n".join(f"> {line}".rstrip() for line in text.strip().splitlines())


def clip(text: str, limit: int = 80) -> str:
    """Shorten to `limit` characters at a word boundary, with an ellipsis if anything was cut."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def reason(value: str) -> str:
    return PASS_REASONS[value]


def and_list(items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


_env = SandboxedEnvironment(
    loader=FileSystemLoader(HERE),
    undefined=StrictUndefined,
    autoescape=False,
    trim_blocks=True,  # a line holding only a {% tag %} leaves no blank line behind
    lstrip_blocks=True,
    keep_trailing_newline=False,
)
_env.filters.update(
    ago=ago,
    days=days,
    first_name=first_name,
    quote=quote,
    clip=clip,
    reason=reason,
    and_list=and_list,
)
