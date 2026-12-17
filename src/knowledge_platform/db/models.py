"""Database schema v1 (PLAN P0.B.3).

Rule R3: every table is generic and reachable from a `domain_id`. There are no
domain-shaped columns: a section's `level` and `label` come from the domain's
hierarchy config (e.g. level='chapter', label='4').

Embeddings, full-text vectors and conversation tables arrive in the phases that need them.
"""

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names, so migrations can refer to them.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _domain_fk() -> Mapped[str]:
    return mapped_column(ForeignKey("domains.id", ondelete="RESTRICT"), index=True)


class Domain(Base):
    """A registered domain pack. Its configuration stays in domains/<id>/domain.yaml."""

    __tablename__ = "domains"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("domain_id", "key"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    domain_id: Mapped[str] = _domain_fk()
    key: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()


class DocumentVersion(Base):
    """Immutable once approved. `valid_until` is inclusive; NULL means open-ended."""

    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "source_id"),
        UniqueConstraint("document_id", "sha256", name="uq_document_versions_document_sha256"),
        CheckConstraint("valid_until IS NULL OR valid_until >= valid_from", name="valid_period"),
        CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')", name="review_status"
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT"), index=True
    )
    source_id: Mapped[str] = mapped_column(String(64))
    version_label: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))  # unique per document, see __table_args__
    blob_key: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    parser_version: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(16), server_default="pending")
    created_at: Mapped[datetime] = _created_at()


class Section(Base):
    __tablename__ = "sections"
    __table_args__ = (
        UniqueConstraint("document_version_id", "position"),
        Index("ix_sections_version_level_label", "document_version_id", "level", "label"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE")
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sections.id", ondelete="CASCADE"), index=True
    )
    level: Mapped[str] = mapped_column(String(64))
    label: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    raw_text: Mapped[str] = mapped_column(Text, server_default="")
    normalised_text: Mapped[str] = mapped_column(Text, server_default="")


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_domain_version", "domain_id", "document_version_id"),
        CheckConstraint("role IN ('child', 'parent')", name="role"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    section_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sections.id", ondelete="CASCADE"), index=True
    )
    # Denormalised from the section so retrieval can filter without joins.
    domain_id: Mapped[str] = mapped_column(ForeignKey("domains.id", ondelete="RESTRICT"))
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE")
    )
    parent_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE")
    )
    # 'child' chunks are searched; 'parent' chunks are the context a child expands to.
    role: Mapped[str] = mapped_column(String(16), server_default="child")
    text: Mapped[str] = mapped_column(Text)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    token_count: Mapped[int | None] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created_at()


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="status"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    domain_id: Mapped[str] = _domain_fk()
    document_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_versions.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), server_default="running")
    parser_name: Mapped[str | None] = mapped_column(Text)
    parser_version: Mapped[str | None] = mapped_column(Text)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# Which document versions make up a corpus release (many-to-many).
corpus_release_versions = Table(
    "corpus_release_versions",
    Base.metadata,
    Column(
        "corpus_release_id",
        ForeignKey("corpus_releases.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "document_version_id",
        ForeignKey("document_versions.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
)


class CorpusRelease(Base):
    """A published, answerable snapshot of a domain's corpus (blueprint §20.3)."""

    __tablename__ = "corpus_releases"
    __table_args__ = (
        UniqueConstraint("domain_id", "label"),
        CheckConstraint("status IN ('draft', 'published', 'retired')", name="status"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    domain_id: Mapped[str] = _domain_fk()
    label: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChunkEmbedding(Base):
    """One vector per chunk per embedding model, so models can be compared side by side.

    The column has no fixed dimension: exact search needs none (Phase 2). An ANN index per
    model can be added later as an expression index with a cast (Phase 4).
    """

    __tablename__ = "chunk_embeddings"

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(200), primary_key=True)
    dimension: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list[float]] = mapped_column(Vector())
    created_at: Mapped[datetime] = _created_at()


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    domain_id: Mapped[str] = _domain_fk()
    user_id: Mapped[str] = mapped_column(String(128), index=True)
    created_at: Mapped[datetime] = _created_at()


class ChatMessage(Base):
    """A user question or an assistant response. `payload` holds the full ChatResponse."""

    __tablename__ = "messages"
    __table_args__ = (CheckConstraint("role IN ('user', 'assistant')", name="role"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = _created_at()


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (CheckConstraint("rating IN (-1, 1)", name="rating"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(String(128))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()


class ReviewRequest(Base):
    """A hand-off to a human reviewer, created only when the user asks for one."""

    __tablename__ = "review_requests"
    __table_args__ = (CheckConstraint("status IN ('open', 'closed')", name="status"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), index=True
    )
    domain_id: Mapped[str] = _domain_fk()
    user_id: Mapped[str] = mapped_column(String(128), index=True)
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default="open")
    created_at: Mapped[datetime] = _created_at()


class StructuredProvision(Base):
    """A value taken from a reviewed source table or rule (blueprint §12.3), with provenance.

    Loaded from the domain pack's `structured/*.yaml`. The source text stays the authority; only
    rows with review_status 'approved' are used by calculators and the `approved_provisions` view.
    """

    __tablename__ = "structured_provisions"
    __table_args__ = (
        UniqueConstraint("domain_id", "dataset", "key", "effective_from"),
        CheckConstraint("review_status IN ('draft', 'approved', 'rejected')", name="review_status"),
        CheckConstraint("value_numeric IS NOT NULL OR value_text IS NOT NULL", name="has_value"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    domain_id: Mapped[str] = _domain_fk()
    dataset: Mapped[str] = mapped_column(String(64))
    topic: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)  # what the dataset holds, for the model
    provision_type: Mapped[str] = mapped_column(String(32))  # 'table_value' | 'parameter'
    key: Mapped[str] = mapped_column(String(64), server_default="")  # row key; '' for scalars
    value_numeric: Mapped[Any | None] = mapped_column(Numeric)
    value_text: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(32))
    conditions: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_until: Mapped[date | None] = mapped_column(Date)  # inclusive
    source_section_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL")
    )
    source_ref: Mapped[str] = mapped_column(Text)  # e.g. "p.142 table row 12, column 'in euro'"
    extraction_method: Mapped[str] = mapped_column(String(32))
    review_status: Mapped[str] = mapped_column(String(16))  # no default: mandatory
    reviewed_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = _created_at()
