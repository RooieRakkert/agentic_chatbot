"""Structured provisions, the approved_provisions view and a read-only role (Phase 7)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-18 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

READONLY_ROLE = "kp_readonly"


def upgrade() -> None:
    op.create_table(
        "structured_provisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("domain_id", sa.String(), nullable=False),
        sa.Column("dataset", sa.String(length=64), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("provision_type", sa.String(length=32), nullable=False),
        sa.Column("key", sa.String(length=64), server_default="", nullable=False),
        sa.Column("value_numeric", sa.Numeric(), nullable=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("unit", sa.String(length=32), nullable=True),
        sa.Column(
            "conditions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("source_section_id", sa.Uuid(), nullable=True),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("extraction_method", sa.String(length=32), nullable=False),
        sa.Column("review_status", sa.String(length=16), nullable=False),
        sa.Column("reviewed_by", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "review_status IN ('draft', 'approved', 'rejected')",
            name=op.f("ck_structured_provisions_review_status"),
        ),
        sa.CheckConstraint(
            "value_numeric IS NOT NULL OR value_text IS NOT NULL",
            name=op.f("ck_structured_provisions_has_value"),
        ),
        sa.ForeignKeyConstraint(
            ["domain_id"],
            ["domains.id"],
            name=op.f("fk_structured_provisions_domain_id_domains"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_section_id"],
            ["sections.id"],
            name=op.f("fk_structured_provisions_source_section_id_sections"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_structured_provisions")),
        sa.UniqueConstraint(
            "domain_id",
            "dataset",
            "key",
            "effective_from",
            name=op.f("uq_structured_provisions_domain_id"),
        ),
    )
    op.create_index(
        op.f("ix_structured_provisions_domain_id"), "structured_provisions", ["domain_id"]
    )
    # Text2SQL reads only this view: approved rows of the domain set for the transaction
    # (SET LOCAL kp.domain_id), never the table. Views run with their owner's rights, so the
    # read-only role needs SELECT on the view only.
    op.execute(
        """
        CREATE VIEW approved_provisions WITH (security_barrier) AS
        SELECT dataset, topic, description, provision_type, key, value_numeric, value_text, unit,
               effective_from, effective_until
        FROM structured_provisions
        WHERE review_status = 'approved'
          AND domain_id = current_setting('kp.domain_id', true)
        """
    )
    op.execute(
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{READONLY_ROLE}') THEN
                CREATE ROLE {READONLY_ROLE} NOLOGIN;
            END IF;
        END $$
        """
    )
    op.execute(f"GRANT SELECT ON approved_provisions TO {READONLY_ROLE}")
    op.execute(f"GRANT {READONLY_ROLE} TO CURRENT_USER")


def downgrade() -> None:
    op.execute("DROP VIEW approved_provisions")  # the role is cluster-wide: other databases
    # of this server (tests, restores) may use it, so it stays
    op.drop_index(op.f("ix_structured_provisions_domain_id"), table_name="structured_provisions")
    op.drop_table("structured_provisions")
