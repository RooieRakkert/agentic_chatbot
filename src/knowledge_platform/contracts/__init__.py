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
    Document,
    DocumentVersion,
    Evidence,
    ParsedDocument,
    ParsedPage,
    Section,
    SectionRef,
)
from knowledge_platform.contracts.domain import DomainConfig, HierarchyLevel, SourceSpec
from knowledge_platform.contracts.protocols import (
    BlobStore,
    DocumentParser,
    Embedder,
    LLMClient,
    Message,
    StructureExtractor,
)

__all__ = [
    "BlobStore",
    "ChatRequest",
    "ChatResponse",
    "ChatStatus",
    "Chunk",
    "Citation",
    "Document",
    "DocumentParser",
    "DocumentVersion",
    "DomainConfig",
    "Embedder",
    "Evidence",
    "HierarchyLevel",
    "LLMClient",
    "Message",
    "ParsedDocument",
    "ParsedPage",
    "ResponseDetail",
    "Section",
    "SectionRef",
    "SourceSpec",
    "StructureExtractor",
]
