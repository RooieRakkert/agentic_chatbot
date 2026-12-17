"""Calculators (P7.B): a domain declares formulas in domain.yaml; the core checks the user's
inputs, looks up approved dataset values valid on the date, and computes exactly.

No calculator code lives in a domain pack and no domain logic lives here: the formula, inputs,
limits and assumptions are configuration, and every value carries its source section.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.contracts import DomainConfig
from knowledge_platform.contracts.structured import (
    Calculation,
    CalculatorInput,
    CalculatorSpec,
    ParameterValue,
)
from knowledge_platform.db import models
from knowledge_platform.structured.formula import FormulaError, evaluate


class CalculationError(ValueError):
    """The calculation cannot be done as asked; the message is safe to show the user."""


@dataclass
class Calculators:
    sessions: sessionmaker[Session]

    def run(
        self, domain: DomainConfig, name: str, raw_inputs: dict[str, Any], on: date
    ) -> Calculation:
        spec = _spec(domain, name)
        inputs = {i.name: _value(i, raw_inputs.get(i.name)) for i in spec.inputs}
        extra = sorted(set(raw_inputs) - set(inputs))
        if extra:
            raise CalculationError(f"unknown input(s) for {name}: {', '.join(extra)}")
        parameters = [self._parameter(domain.id, spec, p.name, inputs, on) for p in spec.parameters]
        values = {k: v for k, v in inputs.items() if isinstance(v, Decimal)}
        values |= {p.name: p.value for p in parameters}
        try:
            result = evaluate(spec.formula, values)
        except FormulaError as exc:
            raise CalculationError(str(exc)) from None
        step = Decimal(1).scaleb(-spec.decimals)
        return Calculation(
            calculator=spec.name,
            result=result.quantize(step, rounding=ROUND_HALF_UP),
            unit=spec.result_unit,
            formula=spec.formula,
            inputs=inputs,
            parameters=parameters,
            assumptions=spec.assumptions,
            on_date=on,
        )

    def _parameter(
        self,
        domain_id: str,
        spec: CalculatorSpec,
        name: str,
        inputs: dict[str, Decimal | str],
        on: date,
    ) -> ParameterValue:
        parameter = next(p for p in spec.parameters if p.name == name)
        key = parameter.key
        if parameter.key_from_input:
            key = _key(inputs[parameter.key_from_input])
        sp = models.StructuredProvision
        query = select(sp).where(
            sp.domain_id == domain_id,
            sp.dataset == parameter.dataset,
            sp.key == key,
            sp.review_status == "approved",
            sp.value_numeric.is_not(None),
            or_(sp.effective_from.is_(None), sp.effective_from <= on),
            or_(sp.effective_until.is_(None), sp.effective_until >= on),
        )
        with self.sessions() as session:
            rows = list(session.scalars(query))
        if len(rows) != 1:
            what = f"{parameter.dataset} '{key}'" if key else parameter.dataset
            problem = "no approved value" if not rows else "more than one approved value"
            raise CalculationError(f"{problem} for {what} on {on.isoformat()}")
        row = rows[0]
        return ParameterValue(
            name=name,
            value=Decimal(str(row.value_numeric)),
            unit=row.unit,
            dataset=row.dataset,
            key=row.key,
            effective_from=row.effective_from,
            source_section_id=str(row.source_section_id) if row.source_section_id else None,
            source_ref=row.source_ref,
        )


def _spec(domain: DomainConfig, name: str) -> CalculatorSpec:
    for spec in domain.calculators:
        if spec.name == name:
            return spec
    known = ", ".join(c.name for c in domain.calculators) or "none"
    raise CalculationError(f"unknown calculator '{name}' (available: {known})")


def _value(spec: CalculatorInput, raw: Any) -> Decimal | str:
    if raw is None or raw == "":
        raise CalculationError(f"missing input '{spec.name}': {spec.description}")
    if spec.type == "key":
        return str(raw).strip()
    try:
        value = Decimal(str(raw).replace(",", "."))
    except InvalidOperation:
        raise CalculationError(f"input '{spec.name}' must be a number, got {raw!r}") from None
    if not value.is_finite():
        raise CalculationError(f"input '{spec.name}' must be a number, got {raw!r}")
    if spec.type == "integer" and value != value.to_integral_value():
        raise CalculationError(f"input '{spec.name}' must be a whole number, got {raw!r}")
    if spec.minimum is not None and value < spec.minimum:
        raise CalculationError(f"input '{spec.name}' must be at least {spec.minimum}")
    if spec.maximum is not None and value > spec.maximum:
        raise CalculationError(f"input '{spec.name}' must be at most {spec.maximum}")
    return value


def _key(value: Decimal | str) -> str:
    return value if isinstance(value, str) else format(value.normalize(), "f")
