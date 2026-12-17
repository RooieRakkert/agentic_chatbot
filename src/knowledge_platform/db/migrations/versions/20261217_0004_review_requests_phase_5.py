"""Review requests (Phase 5)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17 10:11:01.188275
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "review_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("domain_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('open', 'closed')", name=op.f("ck_review_requests_status")),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_review_requests_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["domain_id"],
            ["domains.id"],
            name=op.f("fk_review_requests_domain_id_domains"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_requests")),
    )
    op.create_index(
        op.f("ix_review_requests_conversation_id"),
        "review_requests",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_review_requests_domain_id"), "review_requests", ["domain_id"], unique=False
    )
    op.create_index(
        op.f("ix_review_requests_user_id"), "review_requests", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_review_requests_user_id"), table_name="review_requests")
    op.drop_index(op.f("ix_review_requests_domain_id"), table_name="review_requests")
    op.drop_index(op.f("ix_review_requests_conversation_id"), table_name="review_requests")
    op.drop_table("review_requests")
