"""Retention (blueprint §14.3): delete conversations and hand-off records past their term."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.db import models


def purge(sessions: sessionmaker[Session], older_than_days: int) -> dict[str, int]:
    """Delete conversations (with their messages and feedback) and review requests created
    more than `older_than_days` ago. Returns how many of each were deleted."""
    cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
    with sessions.begin() as session:
        reviews = session.scalars(
            delete(models.ReviewRequest)
            .where(models.ReviewRequest.created_at < cutoff)
            .returning(models.ReviewRequest.id)
        ).all()
        conversations = session.scalars(
            delete(models.Conversation)
            .where(models.Conversation.created_at < cutoff)
            .returning(models.Conversation.id)
        ).all()
    return {"conversations": len(conversations), "review_requests": len(reviews)}
