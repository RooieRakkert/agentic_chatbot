"""Agent contracts (blueprint §11): the generic tool names, and which intent needs which tool."""

from datetime import date

from pydantic import BaseModel, ConfigDict

from knowledge_platform.contracts.chat import Intent

SEARCH_KNOWLEDGE = "search_knowledge"
GET_SECTION = "get_section"
COMPARE_SECTIONS = "compare_sections"
GET_APPLICABLE_VERSION = "get_applicable_version"
REQUEST_HUMAN_REVIEW = "request_human_review"
CALCULATE = "calculate"
QUERY_APPROVED_DATA = "query_approved_data"

TOOL_NAMES = (
    SEARCH_KNOWLEDGE,
    GET_SECTION,
    COMPARE_SECTIONS,
    GET_APPLICABLE_VERSION,
    REQUEST_HUMAN_REVIEW,
    CALCULATE,
    QUERY_APPROVED_DATA,
)

INTENT_TOOLS: dict[Intent, list[str]] = {
    Intent.QUESTION: [SEARCH_KNOWLEDGE],
    Intent.SECTION_LOOKUP: [GET_SECTION, SEARCH_KNOWLEDGE],  # search when the section is unknown
    Intent.COMPARISON: [COMPARE_SECTIONS, SEARCH_KNOWLEDGE],
    Intent.HANDOFF: [REQUEST_HUMAN_REVIEW],
    Intent.OUT_OF_SCOPE: [],
    Intent.CALCULATION: [CALCULATE],  # query_approved_data is optional
}


class ToolCall(BaseModel):
    """One tool call, for the trace."""

    model_config = ConfigDict(extra="forbid")

    name: str
    ok: bool
    ms: float
    detail: str = ""


class VersionInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_title: str
    version_label: str
    valid_from: date
    valid_until: date | None = None
