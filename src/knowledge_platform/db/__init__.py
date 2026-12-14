"""Persistence: SQLAlchemy models and Alembic migrations (schema changes go through migrations)."""

from knowledge_platform.db.models import Base

__all__ = ["Base"]
