"""The chat use case, independent of transport."""

from knowledge_platform.chat.service import ChatService, NotFoundError

__all__ = ["ChatService", "NotFoundError"]
