"""Extension points (PLAN §1.3). Only interfaces we expect >1 implementation of (YAGNI).

Implementations are registered by name in `knowledge_platform.domains.plugins`
and selected per domain in domain.yaml.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any, Literal, Protocol, TypedDict
from uuid import UUID

from knowledge_platform.contracts.agent import VersionInfo
from knowledge_platform.contracts.chat import SectionView
from knowledge_platform.contracts.documents import Evidence, ParsedDocument
from knowledge_platform.contracts.domain import DomainConfig, PageLayout
from knowledge_platform.contracts.retrieval import RetrievalConfig


class InvalidSourceError(ValueError):
    """The source file is malformed or not of the type the parser handles."""


class DocumentParser(Protocol):
    """Turns a source file into pages of text blocks and tables (PDF, HTML, ...).

    Raises InvalidSourceError for files it cannot read.
    """

    name: str
    version: str

    def parse(self, data: bytes, layout: PageLayout | None = None) -> ParsedDocument:
        """`layout` describes the page layout where the domain pack knows it."""
        ...


class Embedder(Protocol):
    """Text -> vectors. Queries and passages are embedded separately because many models
    (e.g. E5) expect a different prefix for each."""

    model_name: str

    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class Message(TypedDict):
    role: Literal["user", "assistant"]
    content: str


class LLMError(RuntimeError):
    """The model provider failed, refused, or is not configured. Message is for logs."""


class LLMClient(Protocol):
    model_name: str

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        json_schema: dict[str, Any] | None = None,
    ) -> str:
        """The model's text reply; valid JSON for `json_schema` when given. Raises LLMError."""
        ...


class Retriever(Protocol):
    def retrieve(
        self, query: str, domain: DomainConfig, *, on_date: date, config: RetrievalConfig
    ) -> list[Evidence]:
        """At most `config.k` best passages for `query`, from versions valid on `on_date`."""
        ...

    def with_parent_context(self, evidence: list[Evidence], domain: DomainConfig) -> list[Evidence]:
        """The passages widened to their parent sections, in the same order."""
        ...

    def section(
        self, level: str, label: str, domain: DomainConfig, *, on_date: date
    ) -> list[Evidence]:
        """The passages of one section and its subsections, in document order."""
        ...

    def sections_by_id(
        self, section_ids: list[UUID], domain: DomainConfig, *, on_date: date
    ) -> list[Evidence]:
        """The passages of the given sections and their subsections, in document order."""
        ...

    def section_view(self, section_id: UUID, domain: DomainConfig) -> SectionView | None:
        """A stored section with its subsections as one text; None outside the domain."""
        ...

    def versions(self, domain: DomainConfig, on_date: date) -> list[VersionInfo]:
        """The document versions valid on `on_date`."""
        ...


class BlobStore(Protocol):
    """Immutable storage for original files and parser artifacts."""

    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...
