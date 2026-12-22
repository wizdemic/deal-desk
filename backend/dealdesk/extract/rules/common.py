"""What every rule detector shares: the version, and how a proposal is made."""

from dealdesk.extract.items import InputMessage, ItemKind, ProposedItem

# The name SPEC F0.5 gives it, apart from the next-step rules' own "rules.v1" (dealdesk/rules/).
# v1 was named "rules.v1" in code; v2 was tuned on the dev golden set (2026-12-23).
VERSION = "rules_extractor.v2"


def propose(
    kind: ItemKind,
    payload: dict,
    matched_text: str,
    message: InputMessage,
    *,
    needs_review: bool = False,
) -> ProposedItem:
    """One proposal from a rule, quoting `matched_text` from `message`."""
    return ProposedItem(
        kind=kind,
        payload=payload,
        matched_text=matched_text.strip(),
        line_ref=message.line_ref,
        extractor=VERSION,
        needs_review=needs_review,
    )
