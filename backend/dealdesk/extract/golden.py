"""Golden scenarios (SPEC §9): real input files, and what a careful broker would log from them.

One folder per scenario, holding either a chat export (`chat.txt`) or email files (`*.eml`,
read in name order), and a `scenario.json` saying who's who and what should be found. See
golden/README.md for the format. The evaluation harness runs an extractor over each scenario
and scores its proposals against the expected items.

Loading is strict. A scenario with a typo (an unknown kind, a line with no message on it, a
sender nobody gave a role) raises instead of loading, because a wrong expectation scores the
extractor wrong without anyone noticing.

Two sets: `dev`, which the extractor is tuned against, and `held_out`, written by someone who
hasn't seen the detectors and never tuned against. Only the held-out score says how the
extractor does on messages it wasn't shaped around.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from dealdesk.extract.items import ChecklistRef, DealContext, InputMessage, ItemKind, Role
from dealdesk.importers.chat_export import parse_chat_export
from dealdesk.importers.email_file import read_email

GOLDEN = Path(__file__).resolve().parents[2] / "golden"  # backend/golden: dev/ and held_out/
ROLES: frozenset[str] = frozenset(("broker", "buyer", "seller", "other"))

# The payload fields an expected item may name, by kind: the ones that say what was found.
# Free text ("what" a promise is for) and scores are left out: they're checked by eye.
FIELDS: dict[ItemKind, frozenset[str]] = {
    ItemKind.DILIGENCE_QUESTION: frozenset(("topic",)),
    ItemKind.CALL_REQUESTED: frozenset(("date",)),
    ItemKind.OFFER: frozenset(("amount", "loi")),
    ItemKind.PASS: frozenset(("reason",)),
    ItemKind.BROKER_PROMISE: frozenset(("due",)),
    ItemKind.BUYER_PROMISE: frozenset(("due",)),
    ItemKind.FUNDS: frozenset(("amount", "financing_type")),
    ItemKind.PAST_ACQUISITION: frozenset(),
    ItemKind.REPLY_CHANNEL_REQUEST: frozenset(("channel", "address")),
    ItemKind.DOCUMENT: frozenset(("item", "direction")),
}


class BadScenario(ValueError):
    """A scenario folder that can't be trusted to score an extractor."""


@dataclass(frozen=True)
class Expected:
    line_ref: str  # the message it's in: "line 4" in a chat, the file name for an email
    kind: ItemKind
    fields: dict  # payload values that must match, e.g. {"amount": 600000}
    note: str = ""  # why, for the reader


@dataclass(frozen=True)
class Scenario:
    name: str  # the folder name
    title: str
    channel: str  # "chat" | "email"
    messages: list[InputMessage]
    ctx: DealContext
    expected: list[Expected]
    traps: dict[str, str]  # line_ref → what a detector could wrongly find there, and why not


def load_set(folder: Path) -> list[Scenario]:
    """Every scenario in a set's folder, by name. An absent folder is an empty set."""
    if not folder.is_dir():
        return []
    return [load_scenario(sub) for sub in sorted(folder.iterdir()) if sub.is_dir()]


def load_scenario(folder: Path) -> Scenario:
    spec_file = folder / "scenario.json"
    if not spec_file.is_file():
        raise BadScenario(f"{folder.name}: no scenario.json")
    try:
        spec = json.loads(spec_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BadScenario(f"{folder.name}: scenario.json isn't valid JSON ({exc})") from exc

    roles = spec.get("roles") or {}
    if bad := {r for r in roles.values() if r not in ROLES}:
        raise BadScenario(f"{folder.name}: unknown roles {sorted(bad)}")

    chat, emails = folder / "chat.txt", sorted(folder.glob("*.eml"))
    if chat.is_file() and not emails:
        channel, messages = "chat", _chat_messages(folder.name, chat, roles, spec)
    elif emails and not chat.is_file():
        channel, messages = "email", _email_messages(folder.name, emails, roles)
    else:
        raise BadScenario(f"{folder.name}: needs either chat.txt or .eml files, not both")

    refs = {m.line_ref for m in messages}
    expected = [_expected(folder.name, raw, channel, refs) for raw in spec.get("expected", [])]
    traps = {}
    for raw in spec.get("traps", []):
        traps[_ref(folder.name, raw, channel, refs)] = str(raw.get("note", ""))
    return Scenario(
        name=folder.name,
        title=str(spec.get("title") or folder.name),
        channel=channel,
        messages=messages,
        ctx=DealContext(
            checklist=tuple(
                ChecklistRef(c["key"], c["label"], tuple(c.get("aliases", ())))
                for c in spec.get("checklist", [])
            )
        ),
        expected=expected,
        traps=traps,
    )


def _chat_messages(name: str, path: Path, roles: dict, spec: dict) -> list[InputMessage]:
    parsed = parse_chat_export(path.read_bytes(), day_first=spec.get("day_first"))
    if parsed.problems or parsed.needs_date_order:
        raise BadScenario(f"{name}: chat.txt doesn't read cleanly: {parsed.problems or 'dates'}")
    return [
        InputMessage(
            line_ref=f"line {m.line}",
            role=_role(name, roles, m.sender),
            sent_at=m.sent_at,
            text=m.text,
            attachment=m.attachment,
        )
        for m in parsed.messages
    ]


def _email_messages(name: str, paths: list[Path], roles: dict) -> list[InputMessage]:
    messages = []
    for path in paths:
        mail = read_email(path.read_bytes())
        if len(mail.attachments) > 1:  # an InputMessage holds one; enough for golden files
            raise BadScenario(f"{name}: {path.name} has more than one attachment")
        messages.append(
            InputMessage(
                line_ref=path.name,
                role=_role(name, roles, mail.sender_address),
                sent_at=mail.sent_at,
                text=mail.text,
                attachment=mail.attachments[0] if mail.attachments else None,
            )
        )
    return messages


def _role(name: str, roles: dict, sender: str) -> Role:
    # Email addresses are matched lowercased, as the email reader gives them.
    role = roles.get(sender) or roles.get(sender.lower())
    if role is None:
        raise BadScenario(f"{name}: no role for sender {sender!r}")
    return role


def _ref(name: str, raw: dict, channel: str, refs: set[str]) -> str:
    """The message an expected item or trap points at: `"line": 4` or `"email": "02.eml"`."""
    ref = f"line {raw['line']}" if channel == "chat" and "line" in raw else raw.get("email")
    if ref not in refs:
        where = raw.get("line", raw.get("email"))
        raise BadScenario(f"{name}: no message starts at {where!r}")
    return ref


def _expected(name: str, raw: dict, channel: str, refs: set[str]) -> Expected:
    try:
        kind = ItemKind(raw["kind"])
    except (KeyError, ValueError) as exc:
        raise BadScenario(f"{name}: unknown kind {raw.get('kind')!r}") from exc
    fields = raw.get("fields", {})
    if extra := set(fields) - FIELDS[kind]:
        raise BadScenario(f"{name}: {kind} can't be matched on {sorted(extra)}")
    return Expected(_ref(name, raw, channel, refs), kind, fields, str(raw.get("note", "")))
