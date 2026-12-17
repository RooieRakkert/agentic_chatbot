"""Retrieval configuration (blueprint §10.2): defaults in settings, overrides per domain pack."""

from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field


class SearchMode(StrEnum):
    VECTOR = "vector"
    LEXICAL = "lexical"
    HYBRID = "hybrid"  # vector + lexical, fused with Reciprocal Rank Fusion


class RetrievalConfig(BaseModel):
    """Every retrieval knob. Exact section references are always looked up first."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: SearchMode = SearchMode.HYBRID
    k: int = Field(default=8, ge=1, description="Evidence passages returned.")
    candidates: int = Field(default=30, ge=1, description="Passages each search contributes.")
    rrf_k: int = Field(default=60, ge=1, description="RRF damping constant (60 is the usual).")
    text_search_config: str = Field(
        default="simple", description="Postgres text search configuration, e.g. 'dutch'."
    )
    query_expansion: bool = Field(
        default=True, description="Add the domain vocabulary's synonyms to the lexical query."
    )
    reranker: str | None = Field(default=None, description="Registered reranker plugin name.")
    rerank_candidates: int = Field(default=20, ge=1, description="Fused passages reranked.")
    parent_context: bool = Field(
        default=False,
        description="Show the LLM each passage's parent section (e.g. the whole article).",
    )
    min_evidence_score: float = Field(
        default=0.80, description="Vector similarity below which a passage is not shown to the LLM."
    )

    def merged(self, overrides: dict[str, Any]) -> Self:
        """A copy with a domain's overrides applied (validated like the defaults)."""
        if not overrides:
            return self
        return self.model_validate(self.model_dump() | overrides)
