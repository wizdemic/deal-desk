"""What every rule detector shares: the version, and how a proposal is made."""

from dealdesk.extract.items import InputMessage, ItemKind, ProposedItem

VERSION = "rules.v2"  # v2: tuned on the dev golden set (2026-12-23)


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
