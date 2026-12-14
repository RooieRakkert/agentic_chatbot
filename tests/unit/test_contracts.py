from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from knowledge_platform.contracts import ChatRequest, Section, SourceSpec
from knowledge_platform.contracts.chat import MAX_MESSAGE_LENGTH

SOURCE = {
    "id": "v1",
    "document": "doc",
    "title": "Doc",
    "url": "https://example.org/doc",
    "version_label": "1",
    "valid_from": date(2025, 2, 1),
}


def test_source_validity_period_must_be_ordered() -> None:
    SourceSpec(**SOURCE, valid_until=date(2025, 2, 1))  # one-day version is fine
    with pytest.raises(ValidationError, match="valid_until must not be before valid_from"):
        SourceSpec(**SOURCE, valid_until=date(2025, 1, 31))


def test_section_labels_are_text() -> None:
    """Identifiers like '4.3a' are text, never numbers (blueprint §9.3)."""
    section = Section(document_version_id=uuid4(), level="rule", label="4.3a", position=0)
    assert section.label == "4.3a"


def test_chat_request_limits_message_length() -> None:
    ChatRequest(domain_id="_fixture", message="x" * MAX_MESSAGE_LENGTH)
    with pytest.raises(ValidationError):
        ChatRequest(domain_id="_fixture", message="x" * (MAX_MESSAGE_LENGTH + 1))
    with pytest.raises(ValidationError):
        ChatRequest(domain_id="_fixture", message="")


def test_chat_request_has_no_identity_fields() -> None:
    """Role and user must come from auth, never from the request body (blueprint §15.2)."""
    assert not {"role", "user", "user_id"} & ChatRequest.model_fields.keys()
