"""Admin API contracts: the review queue and ingestion history."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ReviewRequestView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    domain_id: str
    conversation_id: UUID | None
    user_id: str
    question: str
    status: Literal["open", "closed"]
    created_at: datetime


class IngestionRunView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    domain_id: str
    status: str
    parser_version: str | None
    stats: dict[str, Any]
    error: str | None
    started_at: datetime
    finished_at: datetime | None
