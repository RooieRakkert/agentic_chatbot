from datetime import UTC, datetime
from pathlib import Path

import pytest

from knowledge_platform.contracts.evaluation import EvalMode, EvalRun
from knowledge_platform.evaluation.gates import Gates, check, load_gates


def run(split: str = "test", **aggregate: float) -> EvalRun:
    return EvalRun(
        run_id="r",
        created_at=datetime.now(UTC),
        domain_id="d",
        split=split,
        mode=EvalMode.AGENT,
        dataset_sha256="x",
        case_count=1,
        git_commit="c",
        corpus=[],
        config={},
        environment={},
        aggregate=aggregate,
        by_category={},
        cases=[],
    )


GATES = Gates(min={"behavior_correct": 0.9}, max={"errors": 0}, max_latency_increase=0.2)


def test_passing_run() -> None:
    assert check(run(behavior_correct=0.95, errors=0), GATES) == []


def test_each_breach_is_reported() -> None:
    failures = check(run(behavior_correct=0.8, errors=2), GATES)
    assert failures == ["behavior_correct 0.8 < 0.9", "errors 2 > 0"]


def test_missing_metric_fails() -> None:
    assert check(run(errors=0), GATES) == ["behavior_correct missing < 0.9"]


def test_wrong_split_fails() -> None:
    assert "gates need test/agent" in check(run("dev", behavior_correct=1, errors=0), GATES)[0]


@pytest.mark.parametrize(("after", "passes"), [(1150.0, True), (1300.0, False)])
def test_latency_against_baseline(after: float, passes: bool) -> None:
    baseline = run(latency_total_ms_p95=1000.0)
    candidate = run(behavior_correct=1, errors=0, latency_total_ms_p95=after)
    assert (check(candidate, GATES, baseline) == []) is passes


def test_shipped_gate_files_load(domains_dir: Path) -> None:
    files = sorted(domains_dir.glob("*/evals/gates.yaml"))
    assert len(files) >= 2
    for path in files:
        assert load_gates(path).min
