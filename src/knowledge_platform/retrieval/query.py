"""Query processing: widen a question with the domain vocabulary. The original words stay."""

import re

from knowledge_platform.contracts import Vocabulary


def expand_query(query: str, vocabulary: Vocabulary) -> str:
    """The query plus the synonyms of every vocabulary term it contains.

    Terms match as whole words, case-insensitively (a prefix match would let "ill" match
    "illustrate").
    """
    extra: list[str] = []
    for group in vocabulary.synonyms:
        if any(re.search(rf"\b{re.escape(term)}\b", query, re.IGNORECASE) for term in group):
            extra.extend(t for t in group if t not in extra)
    return f"{query} {' '.join(extra)}" if extra else query
