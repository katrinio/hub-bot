"""add users.broadcast_enabled

Revision ID: b7c3e1d4a9f2
Revises: 5720a0285f36
Create Date: 2026-12-28 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7c3e1d4a9f2"
down_revision: str | Sequence[str] | None = "5720a0285f36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("broadcast_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "broadcast_enabled")
