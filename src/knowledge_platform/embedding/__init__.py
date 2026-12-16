"""Embedder plugins, chosen with KP_EMBEDDER (ADR-012)."""

from knowledge_platform.contracts import Embedder
from knowledge_platform.domains.plugins import Registry
from knowledge_platform.embedding.hashing import HashingEmbedder
from knowledge_platform.embedding.local import SentenceTransformerEmbedder

embedders: Registry[Embedder] = Registry("embedder")
embedders.register("sentence_transformers", SentenceTransformerEmbedder)
embedders.register("hashing", HashingEmbedder)

__all__ = ["embedders"]
