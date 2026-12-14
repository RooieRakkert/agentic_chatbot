"""Document, section and chunk contracts: the data flowing through ingestion and retrieval.

Vocabulary (domain-agnostic, PLAN rule R1):
  document version  an immutable source file with a validity period
  section           a node in the document's structure; its `level` is one of the
                    domain's hierarchy level names (from domain.yaml)
  chunk             a retrieval passage cut from a section
  evidence          a chunk returned by retrieval, with everything needed to cite it
"""

from datetime import date, datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Contract(BaseModel):
    """Base for data contracts: immutable and strict about unknown fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# --- Parser output ---------------------------------------------------------------


class ParsedPage(Contract):
    number: int = Field(ge=1, description="1-based page number in the source file.")
    text: str


class ParsedDocument(Contract):
    """Raw output of a DocumentParser, before structure extraction."""

    pages: list[ParsedPage]
    parser_name: str
    parser_version: str


# --- Stored entities ---------------------------------------------------------------


class Document(Contract):
    """A logical document (all its versions share this record)."""

    id: UUID = Field(default_factory=uuid4)
    domain_id: str
    key: str = Field(description="SourceSpec.document from the domain manifest.")
    title: str


class DocumentVersion(Contract):
    """One immutable source file of a document, with the period it applies to."""

    id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    source_id: str = Field(description="SourceSpec.id from the domain manifest.")
    version_label: str
    valid_from: date
    valid_until: date | None = None
    source_url: HttpUrl
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    blob_key: str = Field(description="Where the original file lives in the BlobStore.")
    retrieved_at: datetime


class Section(Contract):
    id: UUID = Field(default_factory=uuid4)
    document_version_id: UUID
    parent_id: UUID | None = None
    level: str = Field(description="A HierarchyLevel.name from the domain config.")
    label: str | None = Field(
        default=None, description="Identifier as printed, e.g. '4.3' or '2a'. Always text."
    )
    title: str | None = None
    position: int = Field(ge=0, description="Order within the document version.")
    page_start: int | None = None
    page_end: int | None = None
    raw_text: str = ""
    normalised_text: str = ""


class Chunk(Contract):
    id: UUID = Field(default_factory=uuid4)
    section_id: UUID
    # Denormalised from the section so retrieval can filter without joins.
    domain_id: str
    document_version_id: UUID
    parent_chunk_id: UUID | None = None
    text: str
    page_start: int | None = None
    page_end: int | None = None
    token_count: int | None = None
    content_hash: str


# --- Retrieval output -------------------------------------------------------------


class SectionRef(Contract):
    """One step in a section's path, e.g. (level='article', label='4.3', title='Overwerk')."""

    level: str
    display_name: str
    label: str | None = None
    title: str | None = None


class Evidence(Contract):
    """A retrieved passage plus the provenance needed to cite it. Never invented by the LLM."""

    id: UUID = Field(default_factory=uuid4)
    chunk_id: UUID
    document_version_id: UUID
    document_title: str
    section_path: list[SectionRef] = Field(description="Outermost level first.")
    text: str
    page_start: int | None = None
    page_end: int | None = None
    source_url: HttpUrl
    score: float
