"""Run a domain's gold dataset through the real answer pipeline and score it (blueprint §13)."""

import hashlib
import logging
import platform
import subprocess
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.agent import Agent, AgentResult, default_tools
from knowledge_platform.config import Settings
from knowledge_platform.contracts import (
    ChatStatus,
    DomainConfig,
    Evidence,
    Identity,
    LLMError,
    RetrievalConfig,
    SectionRef,
)
from knowledge_platform.contracts.evaluation import CaseResult, EvalCase, EvalMode, EvalRun
from knowledge_platform.db import models
from knowledge_platform.evaluation import metrics as m
from knowledge_platform.evaluation.judge import Judge
from knowledge_platform.generation.answer import PROMPT_VERSION, Answer
from knowledge_platform.generation.pipeline import AnswerPipeline

log = logging.getLogger(__name__)

EVALS_DIR = "evals"
EVAL_IDENTITY = Identity(user_id="evaluation")


class DatasetError(Exception):
    pass


def load_dataset(domain_dir: Path, split: str) -> tuple[list[EvalCase], str]:
    """Cases from `domains/<id>/evals/<split>.jsonl`, plus the file's sha256."""
    path = domain_dir / EVALS_DIR / f"{split}.jsonl"
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise DatasetError(f"{path}: no such dataset split") from None
    cases = []
    for number, line in enumerate(data.decode("utf-8").splitlines(), start=1):
        if line.strip():
            try:
                cases.append(EvalCase.model_validate_json(line))
            except ValueError as exc:
                raise DatasetError(f"{path}:{number}: {exc}") from None
    ids = [case.case_id for case in cases]
    if len(ids) != len(set(ids)):
        raise DatasetError(f"{path}: duplicate case_id")
    return cases, hashlib.sha256(data).hexdigest()


def path_text(path: Sequence[SectionRef]) -> str:
    return "/".join(f"{ref.level}:{ref.label}" if ref.label else ref.level for ref in path)


def run_eval(
    cases: Sequence[EvalCase],
    domain: DomainConfig,
    pipeline: AnswerPipeline,
    sessions: sessionmaker[Session],
    *,
    split: str,
    mode: EvalMode,
    dataset_sha256: str,
    judge: Judge | None = None,
    progress: Callable[[int, int, CaseResult, float], None] | None = None,
    done: Mapping[str, CaseResult] | None = None,
) -> EvalRun:
    """`progress(number, total, result, seconds)` runs after each case evaluated in this call.
    Cases whose id is in `done` (results of an interrupted run) are not evaluated again."""
    settings = pipeline.settings
    validity = _version_validity(sessions, domain.id)
    done = done or {}
    agent = None
    if mode == EvalMode.AGENT:
        tools = default_tools(sessions, pipeline.retriever)
        agent = Agent(pipeline, tools, settings.agent_deadline_seconds)
    results = []
    for number, case in enumerate(cases, start=1):
        if case.case_id in done:
            results.append(done[case.case_id])
            continue
        started = time.perf_counter()
        result = evaluate_case(case, domain, pipeline, mode, validity, judge, agent)
        results.append(result)
        if progress:
            progress(number, len(cases), result, time.perf_counter() - started)
    created = datetime.now(UTC)
    aggregate, by_category = summarise(results)
    return EvalRun(
        run_id=f"{created:%Y%m%d-%H%M%S}-{split}-{mode.value}",
        created_at=created,
        domain_id=domain.id,
        split=split,
        mode=mode,
        dataset_sha256=dataset_sha256,
        case_count=len(cases),
        git_commit=git_commit(),
        corpus=corpus_snapshot(sessions, domain.id, pipeline.retriever),
        config=config_snapshot(settings, pipeline.retrieval_config(domain), mode, judge),
        environment={
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        aggregate=aggregate,
        by_category=by_category,
        cases=results,
    )


def evaluate_case(
    case: EvalCase,
    domain: DomainConfig,
    pipeline: AnswerPipeline,
    mode: EvalMode,
    validity: dict[UUID, tuple[date, date | None]],
    judge: Judge | None,
    agent: Agent | None = None,
) -> CaseResult:
    k = pipeline.retrieval_config(domain).k
    scores: dict[str, float] = {}
    answer: Answer | None = None
    error: str | None = None
    outcome: AgentResult | None = None
    started = time.perf_counter()
    if agent is not None:
        try:
            outcome = agent.run(case.question, domain, EVAL_IDENTITY, on_date=case.question_date)
            answer = outcome.answer
            evidence = outcome.evidence
        except LLMError as exc:
            error, evidence = str(exc), []
        scores["latency_total_ms"] = (time.perf_counter() - started) * 1000
    else:
        evidence = pipeline.retrieve(case.question, domain, case.question_date)
        scores["latency_retrieval_ms"] = (time.perf_counter() - started) * 1000
    relevance = [m.grade(e.section_path, case.expected_sections) for e in evidence]
    if case.expected_sections:
        scores |= _retrieval_scores(case, evidence, relevance, k)

    result = CaseResult(
        case_id=case.case_id,
        category=case.category,
        question=case.question,
        expected_sections=case.expected_sections,
        expected_behavior=case.expected_behavior,
        retrieved=[path_text(e.section_path) for e in evidence],
        relevance=relevance,
        metrics=scores,
        error=error,
    )
    if outcome is not None:
        result.intent = outcome.intent
        result.workflow = outcome.workflow
        if case.expected_intent:
            result.metrics["intent_correct"] = float(outcome.intent == case.expected_intent)
    if mode == EvalMode.RETRIEVAL or error:
        return result

    if answer is None:
        started = time.perf_counter()
        try:
            answer = pipeline.answer(case.question, domain, evidence)
        except LLMError as exc:
            result.error = str(exc)
            return result
        result.metrics["latency_answer_ms"] = (time.perf_counter() - started) * 1000
    result.status = answer.status
    result.answer = answer.answer or answer.clarification_question
    result.cited = [path_text(c.section_path) for c in answer.citations]
    result.metrics |= _answer_scores(case, answer, evidence, validity)
    if judge and answer.status == ChatStatus.ANSWERED and answer.answer:
        try:
            result.metrics |= judge.score(case, answer.answer, answer.evidence or evidence)
        except LLMError as exc:
            result.error = f"judge: {exc}"
    return result


def _retrieval_scores(
    case: EvalCase, evidence: list[Evidence], relevance: list[int], k: int
) -> dict[str, float]:
    scores = {
        f"precision@{k}": m.precision_at_k(relevance, k),
        "hit@1": m.hit_at_k(relevance, 1),
        f"hit@{k}": m.hit_at_k(relevance, k),
        "mrr": m.reciprocal_rank(relevance),
        "map": m.average_precision(relevance),
        f"ndcg@{k}": m.ndcg_at_k(relevance, k, len(case.expected_sections)),
        f"section_recall@{k}": m.section_recall(
            [e.section_path for e in evidence[:k]], case.expected_sections
        ),
    }
    if case.expected_answer_facts:
        retrieved_text = "\n".join(e.text for e in evidence[:k])
        scores["evidence_fact_coverage"] = m.fact_coverage(
            case.expected_answer_facts, retrieved_text
        )
    return scores


def _answer_scores(
    case: EvalCase,
    answer: Answer,
    evidence: list[Evidence],
    validity: dict[UUID, tuple[date, date | None]],
) -> dict[str, float]:
    scores = {"behavior_correct": float(answer.status == case.expected_behavior.status)}
    if answer.status != ChatStatus.ANSWERED:
        return scores
    paths = [c.section_path for c in answer.citations]
    if case.expected_sections and paths:
        relevant = [any(m.matches(p, ref) for ref in case.expected_sections) for p in paths]
        scores["citation_precision"] = sum(relevant) / len(paths)
        scores["citation_recall"] = m.section_recall(paths, case.expected_sections)
    if case.expected_answer_facts:
        scores["answer_fact_recall"] = m.fact_coverage(
            case.expected_answer_facts, answer.answer or ""
        )
    on = case.question_date or date.today()
    cited_versions = [c.document_version_id for c in answer.citations if c.document_version_id]
    if cited_versions:
        scores["temporal_correct"] = float(
            all(_valid(validity[v], on) for v in cited_versions if v in validity)
        )
    return scores


def _valid(period: tuple[date, date | None], on: date) -> bool:
    start, end = period
    return start <= on and (end is None or on <= end)


def summarise(
    results: Sequence[CaseResult],
) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """Mean of every metric over the cases it applies to; latency as p50/p95."""

    def summary(group: Sequence[CaseResult]) -> dict[str, float]:
        values: dict[str, list[float]] = defaultdict(list)
        for result in group:
            for name, value in result.metrics.items():
                values[name].append(value)
        out: dict[str, float] = {"cases": float(len(group))}
        out["errors"] = float(sum(1 for r in group if r.error))
        for name, series in sorted(values.items()):
            if name.startswith("latency_"):
                out[f"{name}_p50"] = m.percentile(series, 50)
                out[f"{name}_p95"] = m.percentile(series, 95)
            else:
                out[name] = m.mean(series)
        return out

    by_category: dict[str, list[CaseResult]] = defaultdict(list)
    for result in results:
        by_category[result.category].append(result)
    return summary(results), {name: summary(group) for name, group in sorted(by_category.items())}


# --- Provenance (blueprint §13.4) ------------------------------------------------------


def git_commit() -> str:
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{head}+dirty" if dirty else head


def _version_validity(
    sessions: sessionmaker[Session], domain_id: str
) -> dict[UUID, tuple[date, date | None]]:
    with sessions() as session:
        rows = session.execute(
            select(
                models.DocumentVersion.id,
                models.DocumentVersion.valid_from,
                models.DocumentVersion.valid_until,
            )
            .join(models.Document)
            .where(models.Document.domain_id == domain_id)
        ).all()
    return {row.id: (row.valid_from, row.valid_until) for row in rows}


def corpus_snapshot(
    sessions: sessionmaker[Session], domain_id: str, retriever: Any
) -> list[dict[str, Any]]:
    """Which source files, parser versions and how many chunks/vectors were searched."""
    embedder = getattr(retriever, "embedder", None)
    model_name = getattr(embedder, "model_name", None)
    with sessions() as session:
        versions = session.scalars(
            select(models.DocumentVersion)
            .join(models.Document)
            .where(models.Document.domain_id == domain_id)
            .order_by(models.DocumentVersion.valid_from)
        ).all()
        snapshot = []
        for version in versions:
            chunks = select(func.count()).where(
                models.Chunk.document_version_id == version.id, models.Chunk.role == "child"
            )
            vectors = (
                select(func.count())
                .select_from(models.ChunkEmbedding)
                .join(models.Chunk)
                .where(
                    models.Chunk.document_version_id == version.id,
                    models.ChunkEmbedding.model == model_name,
                )
            )
            snapshot.append(
                {
                    "source_id": version.source_id,
                    "version_label": version.version_label,
                    "sha256": version.sha256,
                    "parser_version": version.parser_version,
                    "searchable_chunks": session.scalar(chunks),
                    "embedded_chunks": session.scalar(vectors),
                }
            )
    return snapshot


def config_snapshot(
    settings: Settings, retrieval: RetrievalConfig, mode: EvalMode, judge: Judge | None
) -> dict[str, Any]:
    config: dict[str, Any] = {
        "embedder": settings.embedder,
        "embedding_model": settings.embedding_model,
        **{f"retrieval.{key}": value for key, value in retrieval.model_dump(mode="json").items()},
        "max_context_tokens": settings.max_context_tokens,
        "metrics": "knowledge_platform.evaluation.metrics v1",
    }
    if retrieval.reranker is not None:
        config["reranker_model"] = settings.reranker_model
    if mode == EvalMode.FULL:
        config |= {
            "llm": settings.llm,
            "llm_model": settings.llm_model,
            "llm_temperature": settings.llm_temperature,
            "llm_thinking": settings.llm_thinking,
            "prompt_version": PROMPT_VERSION,
            "judge": judge.version if judge else None,
        }
    return config
