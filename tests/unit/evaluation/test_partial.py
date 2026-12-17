"""Saving per-case eval results so an interrupted run can resume."""

from pathlib import Path

import pytest

from knowledge_platform.contracts.evaluation import CaseResult
from knowledge_platform.evaluation.partial import PartialRun, ResumeError

HEADER = {"dataset_sha256": "abc", "judge": True, "config_sha256": None}


def result(case_id: str) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        category="lookup",
        question="q?",
        expected_sections=[],
        expected_behavior="answer",
        retrieved=[],
        relevance=[],
        metrics={"hit@1": 1.0},
    )


def test_saved_results_load_back(tmp_path: Path) -> None:
    partial = PartialRun(tmp_path, "dev", "agent", HEADER)
    partial.start({})
    partial.append(result("a"))
    partial.append(result("b"))

    loaded = PartialRun(tmp_path, "dev", "agent", HEADER).load()

    assert list(loaded) == ["a", "b"]
    assert loaded["a"].metrics == {"hit@1": 1.0}


def test_cut_off_last_line_is_ignored(tmp_path: Path) -> None:
    partial = PartialRun(tmp_path, "dev", "agent", HEADER)
    partial.start({"a": result("a")})
    with partial.path.open("a", encoding="utf-8") as file:
        file.write('{"case_id": "b", "categ')

    assert list(partial.load()) == ["a"]


def test_other_configuration_refuses_to_resume(tmp_path: Path) -> None:
    PartialRun(tmp_path, "dev", "agent", HEADER).start({"a": result("a")})

    with pytest.raises(ResumeError):
        PartialRun(tmp_path, "dev", "agent", HEADER | {"judge": False}).load()


def test_no_file_means_nothing_done_and_remove_is_safe(tmp_path: Path) -> None:
    partial = PartialRun(tmp_path, "dev", "agent", HEADER)

    assert partial.load() == {}
    partial.remove()
