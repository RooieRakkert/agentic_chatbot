"""The evaluation runner end to end on `_fixture`: real database and retrieval, scripted LLM."""

import json
from pathlib import Path

from knowledge_platform.chat import ChatService
from knowledge_platform.contracts import DomainConfig
from knowledge_platform.contracts.evaluation import EvalMode
from knowledge_platform.evaluation.judge import Judge
from knowledge_platform.evaluation.reports import compare, load_run, write_run
from knowledge_platform.evaluation.runner import load_dataset, run_eval
from knowledge_platform.generation.pipeline import AnswerPipeline
from tests.fakes import ScriptedLLM, abstained, answered


def first_passage_or_abstain(system: str, user: str) -> dict[str, object]:
    if "library" in user:
        return abstained("Not about the garden.")
    return answered("See [E1].", ["E1"])


def run(service: ChatService, domains_dir: Path, mode: EvalMode, judge: bool = False):  # type: ignore[no-untyped-def]
    domain: DomainConfig = service.domains["_fixture"]
    cases, sha = load_dataset(domains_dir / "_fixture", "dev")
    llm = ScriptedLLM(first_passage_or_abstain)
    judge_llm = ScriptedLLM(
        lambda s, u: {
            "claims": [{"claim": "x", "supported": True}],
            "facts": [{"fact": "f", "present": True}],
        }
    )
    return run_eval(
        cases,
        domain,
        AnswerPipeline(service.retriever, llm, service.settings),
        service.sessions,
        split="dev",
        mode=mode,
        dataset_sha256=sha,
        judge=Judge(judge_llm) if judge else None,
    )


def test_retrieval_run_scores_and_records_provenance(
    service: ChatService, domains_dir: Path
) -> None:
    result = run(service, domains_dir, EvalMode.RETRIEVAL)

    k = service.settings.retrieval.k
    assert result.case_count == 7
    assert result.aggregate["hit@" + str(k)] >= 0.8  # rule lookups are easy
    by_id = {case.case_id: case for case in result.cases}
    assert by_id["fx-004"].metrics["hit@1"] == 1.0  # exact reference
    assert by_id["fx-004"].retrieved[0] == "part:II/rule:B2"
    assert "hit@1" not in by_id["fx-007"].metrics  # nothing expected, no retrieval score
    assert {c["version_label"] for c in result.corpus} == {"2024", "2025"}
    assert result.corpus[0]["embedded_chunks"] == result.corpus[0]["searchable_chunks"]
    assert result.config["embedding_model"] == "hashing-256" or result.config["embedder"]
    assert by_id["fx-001"].status is None  # retrieval mode makes no LLM calls


def test_full_run_scores_answers(service: ChatService, domains_dir: Path, tmp_path: Path) -> None:
    result = run(service, domains_dir, EvalMode.FULL, judge=True)

    by_id = {case.case_id: case for case in result.cases}
    assert by_id["fx-007"].metrics["behavior_correct"] == 1.0
    assert by_id["fx-004"].metrics["citation_precision"] == 1.0
    assert by_id["fx-004"].metrics["temporal_correct"] == 1.0
    assert by_id["fx-001"].metrics["judged_fact_recall"] == 1.0
    assert result.aggregate["behavior_correct"] >= 6 / 7  # scripted LLM; weak hits abstain
    assert result.config["prompt_version"] == "answer_v2"

    json_path, md_path = write_run(result, tmp_path)
    assert load_run(json_path) == result
    assert json.loads(json_path.read_text(encoding="utf-8"))["split"] == "dev"
    report = md_path.read_text(encoding="utf-8")
    assert "## By category" in report and "fx-" in report
    assert "Fixed (0)" in compare(result, result)


def test_agent_run_records_intent_and_workflow(service: ChatService, domains_dir: Path) -> None:
    result = run(service, domains_dir, EvalMode.AGENT)

    by_id = {case.case_id: case for case in result.cases}
    assert by_id["fx-001"].intent == "question"
    assert by_id["fx-001"].workflow[:3] == ["understand:question", "version:2025", "search"]
    assert "latency_total_ms_p50" in result.aggregate
    assert result.aggregate["errors"] == 0


def test_progress_per_case_and_resume_skips_finished_cases(
    service: ChatService, domains_dir: Path
) -> None:
    domain: DomainConfig = service.domains["_fixture"]
    cases, sha = load_dataset(domains_dir / "_fixture", "dev")
    first = run(service, domains_dir, EvalMode.RETRIEVAL)
    finished = {r.case_id: r for r in first.cases[:3]}
    seen: list[tuple[int, int, str]] = []

    resumed = run_eval(
        cases,
        domain,
        AnswerPipeline(service.retriever, ScriptedLLM(first_passage_or_abstain), service.settings),
        service.sessions,
        split="dev",
        mode=EvalMode.RETRIEVAL,
        dataset_sha256=sha,
        progress=lambda number, total, result, seconds: seen.append(
            (number, total, result.case_id)
        ),
        done=finished,
    )

    assert [number for number, _, _ in seen] == [4, 5, 6, 7]  # finished cases are not re-run
    assert {total for _, total, _ in seen} == {7}
    assert [r.case_id for r in resumed.cases] == [c.case_id for c in cases]  # order kept
    assert resumed.cases[0] is finished[cases[0].case_id]
