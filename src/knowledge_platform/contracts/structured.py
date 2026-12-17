"""Structured data and calculators (blueprint §12, Phase 7).

A domain pack ships reviewed datasets in `structured/<dataset>.yaml` (values taken from source
tables or rules, each with its source section) and declares calculators in `domain.yaml`:
a formula over the user's inputs and dataset values. The core evaluates both generically.
"""

from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from knowledge_platform.contracts.evaluation import parse_reference

NAME_PATTERN = r"^[a-z][a-z0-9_]*$"
ReviewStatus = Literal["draft", "approved", "rejected"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _check_reference(value: str) -> str:
    parse_reference(value)
    return value


# --- Datasets (domain pack files) ----------------------------------------------------------


class TableExtract(_Strict):
    """Where `kp structured extract` reads rows from: one table section, key/value columns."""

    table: str = Field(description="Section path of the table, e.g. 'appendix:M/table:37'.")
    effective_from: date | None = None
    effective_until: date | None = Field(default=None, description="Inclusive.")
    key_value_columns: list[tuple[int, int]] = Field(
        min_length=1, description="0-based column pairs: [[key, value], ...] side by side."
    )

    @field_validator("table")
    @classmethod
    def _reference(cls, value: str) -> str:
        return _check_reference(value)


class ProvisionRow(_Strict):
    key: str = Field(default="", description="Row key within the dataset; '' for one value.")
    value: Decimal | str
    effective_from: date | None = None
    effective_until: date | None = None
    source: str = Field(description="Section path the value comes from.")
    source_ref: str = Field(description="Where exactly: page, row, column.")
    extraction_method: Literal["table_parser", "manual"]

    @field_validator("source")
    @classmethod
    def _reference(cls, value: str) -> str:
        return _check_reference(value)


class Dataset(_Strict):
    """One `structured/<dataset>.yaml`. Rows count only once a reviewer approved the file."""

    dataset: str = Field(pattern=NAME_PATTERN)
    topic: str
    description: str = Field(description="Shown to the model that writes SQL.")
    provision_type: Literal["table_value", "parameter"]
    key_name: str | None = Field(default=None, description="What the key is, e.g. 'ip_nr'.")
    unit: str | None = None
    extract: list[TableExtract] = Field(default_factory=list)
    review_status: ReviewStatus = "draft"
    reviewed_by: str | None = None
    review_notes: str | None = None
    rows: list[ProvisionRow] = Field(default_factory=list)

    @model_validator(mode="after")
    def _approval_is_signed(self) -> Self:
        if self.review_status == "approved" and not self.reviewed_by:
            raise ValueError("review_status 'approved' needs reviewed_by")
        return self


class DatasetSummary(_Strict):
    """What the agent knows about a dataset without loading its rows."""

    dataset: str
    description: str
    unit: str | None
    key_name: str | None
    review_status: ReviewStatus

    @classmethod
    def of(cls, dataset: Dataset) -> "DatasetSummary":
        return cls(
            dataset=dataset.dataset,
            description=dataset.description,
            unit=dataset.unit,
            key_name=dataset.key_name,
            review_status=dataset.review_status,
        )


# --- Calculators (declared in domain.yaml) ---------------------------------------------------


class CalculatorInput(_Strict):
    name: str = Field(pattern=NAME_PATTERN)
    description: str
    type: Literal["number", "integer", "key"] = Field(
        default="number", description="'key': text that only selects a dataset row."
    )
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    unit: str | None = None


class CalculatorParameter(_Strict):
    """A value from an approved dataset, valid on the question's date."""

    name: str = Field(pattern=NAME_PATTERN)
    dataset: str = Field(pattern=NAME_PATTERN)
    key: str = Field(default="", description="Fixed row key; '' for one-value datasets.")
    key_from_input: str | None = Field(default=None, description="Take the row key from input.")


class CalculatorSpec(_Strict):
    name: str = Field(pattern=NAME_PATTERN)
    description: str = Field(description="When to use it; shown to the model choosing a tool.")
    inputs: list[CalculatorInput] = Field(min_length=1)
    parameters: list[CalculatorParameter] = Field(default_factory=list)
    formula: str = Field(description="Arithmetic over input and parameter names: + - * / ( ).")
    result_unit: str
    decimals: int = Field(default=2, ge=0, le=6)
    assumptions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _names(self) -> Self:
        from knowledge_platform.structured.formula import FormulaError, names_in

        inputs = {i.name for i in self.inputs}
        keys = {i.name for i in self.inputs if i.type == "key"}
        known = (inputs - keys) | {p.name for p in self.parameters}
        if len(known | keys) != len(self.inputs) + len(self.parameters):
            raise ValueError(f"calculator {self.name}: duplicate input/parameter names")
        try:
            unknown = names_in(self.formula) - known
        except FormulaError as exc:
            raise ValueError(f"calculator {self.name}: {exc}") from None
        if unknown:
            raise ValueError(
                f"calculator {self.name}: unknown names (or key inputs) in formula: "
                f"{sorted(unknown)}"
            )
        for parameter in self.parameters:
            if parameter.key_from_input and parameter.key_from_input not in inputs:
                raise ValueError(
                    f"calculator {self.name}: parameter {parameter.name} takes its key from "
                    f"unknown input '{parameter.key_from_input}'"
                )
        return self


# --- Results --------------------------------------------------------------------------------


class ParameterValue(_Strict):
    name: str
    value: Decimal
    unit: str | None
    dataset: str
    key: str
    effective_from: date | None
    source_section_id: str | None
    source_ref: str


class Calculation(_Strict):
    """A deterministic result with everything needed to show and check it."""

    calculator: str
    result: Decimal
    unit: str
    formula: str
    inputs: dict[str, Decimal | str]
    parameters: list[ParameterValue]
    assumptions: list[str]
    on_date: date

    def explain(self) -> str:
        """Plain text for the model and the user: inputs, values with sources, formula."""
        lines = [f"Calculation '{self.calculator}' on {self.on_date.isoformat()}:"]
        lines += [f"- input {name} = {_plain(value)}" for name, value in self.inputs.items()]
        for p in self.parameters:
            unit = f" {p.unit}" if p.unit else ""
            lines.append(f"- {p.name} = {_plain(p.value)}{unit} (source: {p.source_ref})")
        lines.append(f"- formula: {self.formula}")
        exact, short = format(self.result, "f"), _plain(self.result)
        shown = exact if exact == short else f"{exact} ({short})"
        lines.append(f"- result: {shown} {self.unit}")
        lines += [f"- assumption: {a}" for a in self.assumptions]
        return "\n".join(lines)


def _plain(value: Decimal | str) -> str:
    return value if isinstance(value, str) else format(value.normalize(), "f")
