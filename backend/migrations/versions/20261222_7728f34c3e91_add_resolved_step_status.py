"""add resolved step status

Revision ID: 7728f34c3e91
Revises: 908a4111447f
Create Date: 2026-12-22 10:00:00.000000

A next step whose trigger stops firing on its own (the buyer got a reply, the seller sent
the item) is closed as `resolved`, so it isn't counted as accepted or dismissed (SPEC F2).
Statuses are stored as text with a CHECK constraint, so adding one means replacing the
constraint, not altering a type. The "one open step" index is unchanged: resolved is closed.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "7728f34c3e91"
down_revision: str | Sequence[str] | None = "908a4111447f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = ("proposed", "accepted", "done", "dismissed", "snoozed")
AFTER = (*BEFORE, "resolved")


def _replace_status_check(statuses: Sequence[str]) -> None:
    allowed = ", ".join(f"'{s}'" for s in statuses)
    op.drop_constraint(op.f("ck_next_step_status"), "next_step", type_="check")
    op.create_check_constraint(op.f("ck_next_step_status"), "next_step", f"status IN ({allowed})")


def upgrade() -> None:
    _replace_status_check(AFTER)


def downgrade() -> None:
    # Fails while any step is resolved: decide what those rows should become first.
    _replace_status_check(BEFORE)
