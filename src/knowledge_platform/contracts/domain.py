"""The domain pack contract: what a `domains/<id>/domain.yaml` file must contain.

Everything that differs between knowledge domains is expressed here as data,
so adding a domain is configuration work, not code work (PLAN rule R2).
"""

import re
from datetime import date
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from knowledge_platform.contracts.agent import INTENT_TOOLS, TOOL_NAMES
from knowledge_platform.contracts.chat import Intent
from knowledge_platform.contracts.retrieval import RetrievalConfig
from knowledge_platform.contracts.structured import CalculatorSpec, DatasetSummary

# Lowercase, starts with a letter or underscore. Used in folder names and DB keys.
DOMAIN_ID_PATTERN = r"^[a-z_][a-z0-9_]*$"

# Section levels the core adds itself; a domain's hierarchy may not use these names.
PREAMBLE_LEVEL = "preamble"  # text before the first heading
TABLE_LEVEL = "table"  # a table, kept as its own section
RESERVED_LEVELS = frozenset({PREAMBLE_LEVEL, TABLE_LEVEL})


class StrictModel(BaseModel):
    """Base for config models: unknown keys are errors, so typos in YAML don't pass silently."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _check_regex(value: str) -> re.Pattern[str]:
    try:
        return re.compile(value)
    except re.error as exc:
        raise ValueError(f"{value!r} is not a valid regular expression: {exc}") from exc


class HierarchyLevel(StrictModel):
    """One level of a domain's document structure, e.g. chapter > article > paragraph."""

    name: str = Field(description="Machine name, used as `Section.level`.")
    display_name: str = Field(description="Human name shown in citations, e.g. 'Chapter'.")
    heading_pattern: str = Field(
        description="Regex matching a heading line of this level. "
        "Named group `label` captures the identifier, optional group `title` the title."
    )
    title_on_next_line: bool = Field(
        default=False,
        description="If the heading line has no title, use the next line as the title.",
    )
    title_in_margin: bool = Field(
        default=False,
        description="For sources read with margin notes: the title is the note beside the "
        "heading (a caption), never the body text after it. A heading without one has no title.",
    )
    depth: int | None = Field(
        default=None,
        ge=0,
        description="Nesting depth. Defaults to the position in the list; set it when two "
        "levels are siblings (e.g. chapters and appendices both at depth 0).",
    )

    @field_validator("heading_pattern")
    @classmethod
    def _pattern_compiles(cls, value: str) -> str:
        if "label" not in _check_regex(value).groupindex:
            raise ValueError("must contain a named group `(?P<label>...)`")
        return value


class PageRange(StrictModel):
    """Inclusive 1-based page range. Written as `3` or `"1-9"` in YAML."""

    first: int = Field(ge=1)
    last: int = Field(ge=1)

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, value: object) -> object:
        if isinstance(value, int):
            return {"first": value, "last": value}
        if isinstance(value, str):
            first, _, last = value.partition("-")
            return {"first": first.strip(), "last": (last or first).strip()}
        return value

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.last < self.first:
            raise ValueError("last page must not be before first page")
        return self


class PageLayout(StrictModel):
    """How to read pages whose margin holds side headings next to the body text (common in
    codes and statutes: a caption and the article number left of the article)."""

    margin_notes_before_x: float = Field(
        gt=0,
        description="Text starting left of this x position (PDF points) that does not run "
        "into the body column is a margin note. Each note is read as one line, before the "
        "body text at the same height; the note nearest the body comes first.",
    )


class SourceSpec(StrictModel):
    """One version of one source document in the domain's manifest.

    Several entries may share a `document` key: those are versions of the same document.
    """

    id: str = Field(pattern=DOMAIN_ID_PATTERN, description="Unique within the domain.")
    document: str = Field(pattern=DOMAIN_ID_PATTERN, description="Logical document key.")
    title: str
    url: HttpUrl = Field(
        description="Canonical public location (for citations and refresh checks)."
    )
    path: str | None = Field(
        default=None,
        description="File shipped inside the domain pack, relative to its folder. "
        "Used instead of downloading (tests, or sources fetched by hand).",
    )
    download_url: HttpUrl | None = Field(
        default=None, description="Direct file URL. Must be on the same host as `url`."
    )
    sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
        description="Pinned checksum. A file that differs is quarantined, never ingested: "
        "a changed document gets a new source entry, which becomes a new version.",
    )
    skip_pages: list[PageRange] = Field(
        default_factory=list,
        description="Pages left out of structure extraction, e.g. cover and table of contents.",
    )
    version_label: str
    valid_from: date
    valid_until: date | None = Field(
        default=None, description="Last day the version applies (inclusive). None = open-ended."
    )
    licence_note: str = ""
    layout: PageLayout | None = Field(
        default=None, description="Page layout hints for the parser (None = plain reading)."
    )
    heading_patterns: dict[str, str | None] = Field(
        default_factory=dict,
        description="Per hierarchy level, a heading pattern used for this source instead of "
        "the level's own; null switches the level off. For a file with a different numbering "
        "scheme than the rest of the domain.",
    )

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.valid_until is not None and self.valid_until < self.valid_from:
            raise ValueError("valid_until must not be before valid_from")
        if self.path is None and self.download_url is None:
            raise ValueError("needs `path` (a file in the pack) or `download_url`")
        if self.download_url is not None and self.download_url.host != self.url.host:
            raise ValueError("download_url must be on the same host as url")
        for level, pattern in self.heading_patterns.items():
            if pattern is not None and "label" not in _check_regex(pattern).groupindex:
                raise ValueError(f"heading_patterns.{level}: needs a named group `(?P<label>...)`")
        return self

    def is_skipped(self, page: int) -> bool:
        return any(pages.first <= page <= pages.last for pages in self.skip_pages)


class NormalisationConfig(StrictModel):
    drop_line_patterns: list[str] = Field(
        default_factory=list,
        description="Regexes for lines to remove everywhere, e.g. running headers and footers.",
    )

    @field_validator("drop_line_patterns")
    @classmethod
    def _patterns_compile(cls, values: list[str]) -> list[str]:
        for value in values:
            _check_regex(value)
        return values


class ChunkingConfig(StrictModel):
    """Structural chunking: retrieve small child chunks, expand them to their parent."""

    parent_level: str | None = Field(
        default=None, description="Level whose full text forms a parent chunk (None = none)."
    )
    child_level: str | None = Field(
        default=None, description="Level whose sections form child chunks (None = deepest)."
    )
    max_child_tokens: int = Field(default=400, ge=50)
    max_parent_tokens: int = Field(default=2000, ge=50)


class ReferencePattern(StrictModel):
    """How users cite a section in a question, e.g. 'art. 4.3' -> level article, label 4.3."""

    level: str
    pattern: str = Field(description="Regex with a named group `(?P<label>...)`.")

    @field_validator("pattern")
    @classmethod
    def _pattern_compiles(cls, value: str) -> str:
        if "label" not in _check_regex(value).groupindex:
            raise ValueError("must contain a named group `(?P<label>...)`")
        return value


class Vocabulary(StrictModel):
    """Domain terms, from `vocabulary.yaml` in the pack. Used to widen lexical search."""

    synonyms: list[list[str]] = Field(
        default_factory=list,
        description="Groups of interchangeable terms: everyday words, formal terms, "
        "abbreviations. A question containing one term also searches for the others.",
    )

    @field_validator("synonyms")
    @classmethod
    def _groups_have_two_terms(cls, groups: list[list[str]]) -> list[list[str]]:
        for group in groups:
            if len(group) < 2:
                raise ValueError(f"synonym group {group} needs at least two terms")
        return groups


class DomainConfig(StrictModel):
    """Everything the core needs to know about one knowledge domain."""

    id: str = Field(pattern=DOMAIN_ID_PATTERN)
    name: str
    language: str = Field(description="ISO 639-1 code, e.g. 'nl'.", min_length=2, max_length=2)
    description: str
    test_only: bool = Field(
        default=False, description="Pack for automated tests only: the API does not serve it."
    )
    scope: list[str] = Field(min_length=1, description="What questions this domain answers.")
    out_of_scope: list[str] = Field(default_factory=list)
    disclaimer: str
    abstention_message: str = Field(
        default="I cannot answer this question from the indexed sources.",
        description="Shown when the assistant abstains, in the domain's language.",
    )
    sources: list[SourceSpec] = Field(min_length=1)
    hierarchy: list[HierarchyLevel] = Field(
        min_length=1, description="Structure levels, outermost first."
    )
    parser: str = Field(description="Name of a registered DocumentParser plugin.")
    normalisation: NormalisationConfig = Field(default_factory=NormalisationConfig)
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    references: list[ReferencePattern] = Field(
        default_factory=list, description="Exact section lookups for questions that cite one."
    )
    preamble_display_name: str = "Preamble"
    table_display_name: str = "Table"
    intents: list[Intent] = Field(
        default_factory=lambda: [Intent.QUESTION, Intent.OUT_OF_SCOPE],
        description="What the agent recognises; each intent needs its tools enabled.",
    )
    enabled_tools: list[str] = Field(
        default_factory=lambda: ["search_knowledge", "get_applicable_version"],
        description=f"Agent tools this domain may use, from: {', '.join(TOOL_NAMES)}.",
    )
    handoff_message: str = Field(
        default="Your question has been passed to a human reviewer.",
        description="Shown after a hand-off to a person, in the domain's language.",
    )
    retrieval: dict[str, Any] = Field(
        default_factory=dict,
        description="Overrides of the default RetrievalConfig, e.g. text_search_config: dutch.",
    )
    vocabulary: Vocabulary = Field(default_factory=Vocabulary)
    calculators: list[CalculatorSpec] = Field(
        default_factory=list,
        description="Formulas over user input and approved datasets (structured/*.yaml).",
    )
    datasets: list[DatasetSummary] = Field(
        default_factory=list, description="Filled by the loader from structured/*.yaml."
    )

    @model_validator(mode="after")
    def _names_valid(self) -> Self:
        level_names = [level.name for level in self.hierarchy]
        for what, names in (
            ("hierarchy level name", level_names),
            ("source id", [source.id for source in self.sources]),
        ):
            duplicates = sorted({n for n in names if names.count(n) > 1})
            if duplicates:
                raise ValueError(f"duplicate {what}(s): {', '.join(duplicates)}")
        reserved = sorted(RESERVED_LEVELS & set(level_names))
        if reserved:
            raise ValueError(f"level name(s) reserved by the core: {', '.join(reserved)}")
        for source in self.sources:
            unknown = sorted(set(source.heading_patterns) - set(level_names))
            if unknown:
                raise ValueError(
                    f"source '{source.id}': heading_patterns for unknown level(s): "
                    + ", ".join(unknown)
                )
        for reference in self.references:
            if reference.level not in level_names:
                raise ValueError(f"references: level '{reference.level}' is not a hierarchy level")
        for field in ("parent_level", "child_level"):
            name = getattr(self.chunking, field)
            if name is not None and name not in level_names:
                raise ValueError(f"chunking.{field} '{name}' is not a hierarchy level")
        RetrievalConfig().merged(self.retrieval)  # unknown keys or wrong types fail here
        unknown_tools = sorted(set(self.enabled_tools) - set(TOOL_NAMES))
        if unknown_tools:
            raise ValueError(f"enabled_tools: unknown tool(s): {', '.join(unknown_tools)}")
        if "calculate" in self.enabled_tools and not self.calculators:
            raise ValueError("enabled_tools has 'calculate' but no calculators are declared")
        names = [c.name for c in self.calculators]
        if len(names) != len(set(names)):
            raise ValueError("duplicate calculator name(s)")
        datasets = {d.dataset for d in self.datasets}
        for calculator in self.calculators:
            for parameter in calculator.parameters:
                if parameter.dataset not in datasets:
                    raise ValueError(
                        f"calculator '{calculator.name}' uses unknown dataset "
                        f"'{parameter.dataset}' (no structured/{parameter.dataset}.yaml)"
                    )
        for intent in self.intents:
            missing = [t for t in INTENT_TOOLS[intent] if t not in self.enabled_tools]
            if missing:
                raise ValueError(f"intent '{intent}' needs enabled_tools: {', '.join(missing)}")
        return self

    def depth(self, level_name: str) -> int:
        """Nesting depth of a hierarchy level (0 = outermost)."""
        for index, level in enumerate(self.hierarchy):
            if level.name == level_name:
                return index if level.depth is None else level.depth
        raise KeyError(level_name)

    def display_name(self, level_name: str) -> str:
        """Human name of a section level, including the core's reserved levels."""
        if level_name == PREAMBLE_LEVEL:
            return self.preamble_display_name
        if level_name == TABLE_LEVEL:
            return self.table_display_name
        return next(lvl.display_name for lvl in self.hierarchy if lvl.name == level_name)
