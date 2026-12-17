"""A file's checksum is unique per document, not globally

One file may hold several documents (a code of conduct and its regulations, ingested as two
sources with different page ranges), and two domains may ingest the same file.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-17 12:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("uq_document_versions_sha256", "document_versions", type_="unique")
    op.create_unique_constraint(
        "uq_document_versions_document_sha256", "document_versions", ["document_id", "sha256"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_document_versions_document_sha256", "document_versions", type_="unique")
    op.create_unique_constraint("uq_document_versions_sha256", "document_versions", ["sha256"])
