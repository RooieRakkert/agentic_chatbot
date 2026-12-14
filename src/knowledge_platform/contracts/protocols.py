"""Extension points (PLAN §1.3). Only interfaces we expect >1 implementation of (YAGNI).

Implementations are registered by name in `knowledge_platform.domains.plugins`
and selected per domain in domain.yaml.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Protocol, TypedDict

from knowledge_platform.contracts.documents import DocumentVersion, ParsedDocument, Section
from knowledge_platform.contracts.domain import HierarchyLevel


class DocumentParser(Protocol):
    """Turns a source file into page text (PDF, HTML, ...)."""

    name: str
    version: str

    def parse(self, path: Path) -> ParsedDocument: ...


class StructureExtractor(Protocol):
    """Finds the section tree in parsed text, using the domain's hierarchy levels."""

    def extract(
        self,
        document: ParsedDocument,
        version: DocumentVersion,
        hierarchy: Sequence[HierarchyLevel],
    ) -> list[Section]: ...


class Embedder(Protocol):
    model_name: str
    dimension: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMClient(Protocol):
    model_name: str

    def complete(self, messages: Sequence[Message]) -> str: ...


class BlobStore(Protocol):
    """Immutable storage for original files and parser artifacts."""

    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...
