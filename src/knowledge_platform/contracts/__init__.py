"""Shared contracts: the data models and interfaces every workstream codes against.

Import from here (`from knowledge_platform.contracts import Chunk`) rather than from
the submodules, so the submodule layout can change without touching callers.
"""

from knowledge_platform.contracts.chat import (
    ChatRequest,
    ChatResponse,
    ChatStatus,
    Citation,
    ResponseDetail,
)
from knowledge_platform.contracts.documents import (
    Chunk,
    ChunkRole,
    Document,
    DocumentVersion,
    Evidence,
    IngestionReport,
    ParsedDocument,
    ParsedElement,
    ParsedPage,
    Section,
    SectionRef,
)
from knowledge_platform.contracts.domain import (
    PREAMBLE_LEVEL,
    TABLE_LEVEL,
    ChunkingConfig,
    DomainConfig,
    HierarchyLevel,
    NormalisationConfig,
    PageRange,
    SourceSpec,
)
from knowledge_platform.contracts.protocols import (
    BlobStore,
    DocumentParser,
    Embedder,
    InvalidSourceError,
    LLMClient,
    Message,
)

__all__ = [
    "PREAMBLE_LEVEL",
    "TABLE_LEVEL",
    "BlobStore",
    "ChatRequest",
    "ChatResponse",
    "ChatStatus",
    "Chunk",
    "ChunkRole",
    "ChunkingConfig",
    "Citation",
    "Document",
    "DocumentParser",
    "DocumentVersion",
    "DomainConfig",
    "Embedder",
    "Evidence",
    "HierarchyLevel",
    "IngestionReport",
    "InvalidSourceError",
    "LLMClient",
    "Message",
    "NormalisationConfig",
    "PageRange",
    "ParsedDocument",
    "ParsedElement",
    "ParsedPage",
    "ResponseDetail",
    "Section",
    "SectionRef",
    "SourceSpec",
]
