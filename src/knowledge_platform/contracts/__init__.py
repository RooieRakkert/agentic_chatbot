"""Shared contracts: the data models and interfaces every workstream codes against.

Import from here (`from knowledge_platform.contracts import Chunk`) rather than from
the submodules, so the submodule layout can change without touching callers.
"""

from knowledge_platform.contracts.chat import (
    ChatRequest,
    ChatResponse,
    ChatStatus,
    Citation,
    Conversation,
    ConversationMessage,
    DomainInfo,
    FeedbackRequest,
    IndexedVersion,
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
    Vocabulary,
)
from knowledge_platform.contracts.identity import Identity, Role
from knowledge_platform.contracts.protocols import (
    BlobStore,
    DocumentParser,
    Embedder,
    InvalidSourceError,
    LLMClient,
    LLMError,
    Message,
    Retriever,
)
from knowledge_platform.contracts.retrieval import RetrievalConfig, SearchMode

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
    "Conversation",
    "ConversationMessage",
    "Document",
    "DocumentParser",
    "DocumentVersion",
    "DomainConfig",
    "DomainInfo",
    "Embedder",
    "Evidence",
    "FeedbackRequest",
    "HierarchyLevel",
    "Identity",
    "IndexedVersion",
    "IngestionReport",
    "InvalidSourceError",
    "LLMClient",
    "LLMError",
    "Message",
    "NormalisationConfig",
    "PageRange",
    "ParsedDocument",
    "ParsedElement",
    "ParsedPage",
    "ResponseDetail",
    "RetrievalConfig",
    "Retriever",
    "Role",
    "SearchMode",
    "Section",
    "SectionRef",
    "SourceSpec",
    "Vocabulary",
]
