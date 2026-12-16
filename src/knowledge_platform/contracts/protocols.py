"""Extension points (PLAN §1.3). Only interfaces we expect >1 implementation of (YAGNI).

Implementations are registered by name in `knowledge_platform.domains.plugins`
and selected per domain in domain.yaml.
"""

from collections.abc import Sequence
from typing import Literal, Protocol, TypedDict

from knowledge_platform.contracts.documents import ParsedDocument


class InvalidSourceError(ValueError):
    """The source file is malformed or not of the type the parser handles."""


class DocumentParser(Protocol):
    """Turns a source file into pages of text blocks and tables (PDF, HTML, ...).

    Raises InvalidSourceError for files it cannot read.
    """

    name: str
    version: str

    def parse(self, data: bytes) -> ParsedDocument: ...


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
