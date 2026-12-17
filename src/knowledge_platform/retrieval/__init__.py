"""Retrieval: question -> ranked, citable Evidence (exact references, vector, full-text, RRF,
optional reranking). Configured per call by RetrievalConfig."""

from knowledge_platform.retrieval.hybrid import HybridRetriever

__all__ = ["HybridRetriever"]
