"""The domain pack contract: what a `domains/<id>/domain.yaml` file must contain.

Everything that differs between knowledge domains is expressed here as data,
so adding a domain is configuration work, not code work (PLAN rule R2).
"""

import re
from datetime import date
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

# Lowercase, starts with a letter or underscore. Used in folder names and DB keys.
DOMAIN_ID_PATTERN = r"^[a-z_][a-z0-9_]*$"


class StrictModel(BaseModel):
    """Base for config models: unknown keys are errors, so typos in YAML don't pass silently."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class HierarchyLevel(StrictModel):
    """One level of a domain's document structure, e.g. chapter > article > paragraph."""

    name: str = Field(description="Machine name, used as `Section.level`.")
    display_name: str = Field(description="Human name shown in citations, e.g. 'Chapter'.")
    heading_pattern: str = Field(
        description="Regex matching a heading line of this level. "
        "Named group `label` captures the identifier, optional group `title` the title."
    )

    @field_validator("heading_pattern")
    @classmethod
    def _pattern_compiles(cls, value: str) -> str:
        try:
            compiled = re.compile(value)
        except re.error as exc:
            raise ValueError(f"not a valid regular expression: {exc}") from exc
        if "label" not in compiled.groupindex:
            raise ValueError("must contain a named group `(?P<label>...)`")
        return value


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
    version_label: str
    valid_from: date
    valid_until: date | None = Field(
        default=None, description="Last day the version applies (inclusive). None = open-ended."
    )
    licence_note: str = ""

    @model_validator(mode="after")
    def _dates_in_order(self) -> Self:
        if self.valid_until is not None and self.valid_until < self.valid_from:
            raise ValueError("valid_until must not be before valid_from")
        return self


class DomainConfig(StrictModel):
    """Everything the core needs to know about one knowledge domain."""

    id: str = Field(pattern=DOMAIN_ID_PATTERN)
    name: str
    language: str = Field(description="ISO 639-1 code, e.g. 'nl'.", min_length=2, max_length=2)
    description: str
    scope: list[str] = Field(min_length=1, description="What questions this domain answers.")
    out_of_scope: list[str] = Field(default_factory=list)
    disclaimer: str
    sources: list[SourceSpec] = Field(min_length=1)
    hierarchy: list[HierarchyLevel] = Field(
        min_length=1, description="Structure levels, outermost first."
    )
    parser: str = Field(description="Name of a registered DocumentParser plugin.")
    enabled_tools: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _names_unique(self) -> Self:
        for what, names in (
            ("hierarchy level name", [level.name for level in self.hierarchy]),
            ("source id", [source.id for source in self.sources]),
        ):
            duplicates = sorted({n for n in names if names.count(n) > 1})
            if duplicates:
                raise ValueError(f"duplicate {what}(s): {', '.join(duplicates)}")
        return self
