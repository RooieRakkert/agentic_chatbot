"""`kp embed`: give every searchable (child) chunk a vector for the configured model.

Idempotent: only chunks without a vector for this model are embedded, so a re-run after a
re-ingest embeds just what changed. Vectors of other models are kept (compare models in Phase 4).
"""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.contracts import ChunkRole, Embedder
from knowledge_platform.db import models

BATCH = 64


def embed_domain(
    domain_id: str,
    sessions: sessionmaker[Session],
    embedder: Embedder,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Embed missing child chunks of a domain. Returns how many were embedded."""
    with sessions() as session:
        already = select(models.ChunkEmbedding.chunk_id).where(
            models.ChunkEmbedding.model == embedder.model_name
        )
        todo = session.execute(
            select(models.Chunk.id, models.Chunk.text)
            .where(
                models.Chunk.domain_id == domain_id,
                models.Chunk.role == ChunkRole.CHILD,
                models.Chunk.id.not_in(already),
            )
            .order_by(models.Chunk.id)
        ).all()

    for start in range(0, len(todo), BATCH):
        batch = todo[start : start + BATCH]
        vectors = embedder.embed_documents([text for _, text in batch])
        with sessions.begin() as session:
            session.add_all(
                models.ChunkEmbedding(
                    chunk_id=chunk_id,
                    model=embedder.model_name,
                    dimension=len(vector),
                    embedding=vector,
                )
                for (chunk_id, _), vector in zip(batch, vectors, strict=True)
            )
        if progress:
            progress(start + len(batch), len(todo))
    return len(todo)
