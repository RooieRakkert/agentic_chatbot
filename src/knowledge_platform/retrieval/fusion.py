"""Reciprocal Rank Fusion (Cormack et al., 2009): combine rankings without comparing scores."""

from collections import defaultdict
from collections.abc import Hashable, Sequence


def reciprocal_rank_fusion[T: Hashable](rankings: Sequence[Sequence[T]], k: int = 60) -> list[T]:
    """Items ordered by the sum of 1 / (k + rank) over the rankings they appear in.

    Ties keep the order in which items were first seen, so results are deterministic.
    """
    scores: dict[T, float] = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] += 1.0 / (k + rank)
    return sorted(scores, key=lambda item: -scores[item])
