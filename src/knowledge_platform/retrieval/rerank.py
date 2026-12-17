"""Rerankers: score (question, passage) pairs jointly, more accurately than embeddings can."""

from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol

from knowledge_platform.config import get_settings
from knowledge_platform.domains.plugins import Registry

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder


class Reranker(Protocol):
    model_name: str

    def scores(self, query: str, passages: Sequence[str]) -> list[float]:
        """One relevance score per passage; higher is better."""
        ...


class CrossEncoderReranker:
    """A local cross-encoder (sentence-transformers), model from KP_RERANKER_MODEL."""

    def __init__(self) -> None:
        self.model_name = get_settings().reranker_model
        self._model: CrossEncoder | None = None

    def scores(self, query: str, passages: Sequence[str]) -> list[float]:
        if self._model is None:  # loading takes seconds: only when first needed
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        return [float(s) for s in self._model.predict([(query, p) for p in passages])]


rerankers: Registry[Reranker] = Registry("reranker")
rerankers.register("cross_encoder", CrossEncoderReranker)
