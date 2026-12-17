"""Document, section and chunk contracts: the data flowing through ingestion and retrieval.

Vocabulary (domain-agnostic, PLAN rule R1):
  document version  an immutable source file with a validity period
  section           a node in the document's structure; its `level` is one of the
                    domain's hierarchy level names (from domain.yaml)
  chunk             a retrieval passage cut from a section
  evidence          a chunk returned by retrieval, with everything needed to cite it
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Contract(BaseModel):
    """Base for data contracts: immutable and strict about unknown fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# --- Parser output ---------------------------------------------------------------


class ParsedElement(Contract):
    """A block of text, a table, or a margin note (a side heading, e.g. an article caption),
    in reading order."""

    kind: Literal["text", "table", "note"]
    text: str = Field(description="The text; for a table, a Markdown rendering of `rows`.")
    rows: list[list[str]] | None = Field(default=None, description="Table cells, header first.")


class ParsedPage(Contract):
    number: int = Field(ge=1, description="1-based page number in the source file.")
    elements: list[ParsedElement]

    @property
    def char_count(self) -> int:
        return sum(len(element.text.strip()) for element in self.elements)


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


class ChunkRole(StrEnum):
    CHILD = "child"  # searched by retrieval
    PARENT = "parent"  # not searched; the larger context a child expands to


class Chunk(Contract):
    id: UUID = Field(default_factory=uuid4)
    section_id: UUID
    role: ChunkRole = ChunkRole.CHILD
    # Denormalised from the section so retrieval can filter without joins.
    domain_id: str
    document_version_id: UUID
    parent_chunk_id: UUID | None = None
    text: str
    page_start: int | None = None
    page_end: int | None = None
    token_count: int | None = Field(default=None, description="Approximate (chars / 4).")
    content_hash: str


# --- Retrieval output -------------------------------------------------------------


class SectionRef(Contract):
    """One step in a section's path, e.g. (level='article', label='4.3', title='Overwerk')."""

    level: str
    display_name: str
    label: str | None = None
    title: str | None = None

    def __str__(self) -> str:
        """E.g. 'Article 4.3 Overtime'."""
        return " ".join(part for part in (self.display_name, self.label, self.title) if part)


class Evidence(Contract):
    """A retrieved passage plus the provenance needed to cite it. Never invented by the LLM."""

    id: UUID = Field(default_factory=uuid4)
    chunk_id: UUID
    section_id: UUID
    document_version_id: UUID
    document_title: str
    version_label: str
    section_path: list[SectionRef] = Field(description="Outermost level first.")
    text: str
    page_start: int | None = None
    page_end: int | None = None
    source_url: HttpUrl
    score: float


# --- Ingestion QA ------------------------------------------------------------------


class IngestionReport(Contract):
    """What one ingestion of one source produced, and what looks wrong (blueprint §8.10)."""

    domain_id: str
    source_id: str
    version_label: str
    sha256: str
    parser: str
    status: Literal["ingested", "unchanged"]
    page_count: int
    skipped_pages: list[int] = Field(default_factory=list)
    empty_pages: list[int] = Field(
        default_factory=list,
        description="Kept pages with no content after cleanup (blank, or only headers).",
    )
    low_text_pages: list[int] = Field(
        default_factory=list,
        description="Kept pages with almost no extractable text: possibly scans needing OCR.",
    )
    sections_per_level: dict[str, int] = Field(default_factory=dict)
    chunks_per_role: dict[str, int] = Field(default_factory=dict)
    duplicate_labels: list[str] = Field(
        default_factory=list, description="Same level + label twice under one parent."
    )
    numbering_gaps: list[str] = Field(default_factory=list)
    empty_sections: list[str] = Field(default_factory=list)
    table_count: int = 0
