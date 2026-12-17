"""Release gates (blueprint §13.6): an evaluation run passes or fails documented thresholds.

Thresholds live in the domain pack (`evals/gates.yaml`): a domain reviewer sets them after a
baseline, the core only applies them.
"""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from knowledge_platform.contracts.evaluation import EvalMode, EvalRun

LATENCY_METRIC = "latency_total_ms_p95"


class Gates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    split: str = Field(default="test", description="The split a release must be judged on.")
    mode: EvalMode = EvalMode.AGENT
    min: dict[str, float] = Field(default_factory=dict, description="Metric must be >= value.")
    max: dict[str, float] = Field(default_factory=dict, description="Metric must be <= value.")
    max_latency_increase: float | None = Field(
        default=None,
        ge=0,
        description="Allowed relative rise of P95 latency against the baseline run (0.2 = 20%).",
    )
    reviewed_by: str | None = None


def load_gates(path: Path) -> Gates:
    return Gates.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


def check(run: EvalRun, gates: Gates, baseline: EvalRun | None = None) -> list[str]:
    """Reasons the run fails; empty when it passes."""
    failures = []
    if run.split != gates.split or run.mode != gates.mode:
        failures.append(
            f"run is {run.split}/{run.mode}, gates need {gates.split}/{gates.mode.value}"
        )
    for metric, limit in gates.min.items():
        value = run.aggregate.get(metric)
        if value is None or value < limit:
            failures.append(f"{metric} {_show(value)} < {limit:g}")
    for metric, limit in gates.max.items():
        value = run.aggregate.get(metric)
        if value is None or value > limit:
            failures.append(f"{metric} {_show(value)} > {limit:g}")
    if gates.max_latency_increase is not None and baseline is not None:
        before = baseline.aggregate.get(LATENCY_METRIC)
        after = run.aggregate.get(LATENCY_METRIC)
        if before and after and after > before * (1 + gates.max_latency_increase):
            failures.append(
                f"{LATENCY_METRIC} rose {after / before - 1:.0%} "
                f"(allowed {gates.max_latency_increase:.0%})"
            )
    return failures


def _show(value: float | None) -> str:
    return "missing" if value is None else f"{value:.3g}"
