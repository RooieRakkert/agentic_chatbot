"""Chunk role: 'child' chunks are searched, 'parent' chunks are expansion context.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chunks", sa.Column("role", sa.String(length=16), server_default="child", nullable=False)
    )
    op.create_check_constraint(op.f("ck_chunks_role"), "chunks", "role IN ('child', 'parent')")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_chunks_role"), "chunks", type_="check")
    op.drop_column("chunks", "role")
