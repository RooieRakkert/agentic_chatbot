"""`kp ingest`: acquire -> validate -> parse -> normalise -> structure -> chunk -> store.

Every run is recorded in `ingestion_runs` in its own transaction, so a failure stays visible
even though the content transaction rolled back. Re-running is always safe: IDs are
deterministic and a version's content is replaced as a whole.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.config import Settings
from knowledge_platform.contracts import (
    BlobStore,
    DocumentVersion,
    DomainConfig,
    IngestionReport,
    InvalidSourceError,
    SourceSpec,
)
from knowledge_platform.db import repositories as repo
from knowledge_platform.ingestion.acquisition import (
    SourceError,
    acquire,
    blob_key,
    quarantine_key,
    sha256_of,
    validate,
)
from knowledge_platform.ingestion.chunking import chunk_sections
from knowledge_platform.ingestion.normalisation import prepare_blocks
from knowledge_platform.ingestion.parsers import parsers
from knowledge_platform.ingestion.report import build_report, render_markdown
from knowledge_platform.ingestion.structure import extract_sections


@dataclass(frozen=True)
class IngestContext:
    sessions: sessionmaker[Session]
    blobs: BlobStore
    settings: Settings


def ingest_domain(
    config: DomainConfig, domain_dir: Path, ctx: IngestContext, *, force: bool = False
) -> list[IngestionReport]:
    """Ingest every source of a domain. Stops at the first failing source."""
    with ctx.sessions.begin() as session:
        repo.ensure_domain(session, config)
    return [ingest_source(config, domain_dir, s, ctx, force=force) for s in config.sources]


def ingest_source(
    config: DomainConfig,
    domain_dir: Path,
    source: SourceSpec,
    ctx: IngestContext,
    *,
    force: bool = False,
) -> IngestionReport:
    parser = parsers.create(config.parser)
    with ctx.sessions.begin() as session:
        run_id = repo.start_run(session, config.id, parser.name, parser.version)
    try:
        report, version_id = _ingest(config, domain_dir, source, ctx, force=force)
    except Exception as exc:
        with ctx.sessions.begin() as session:
            repo.finish_run(session, run_id, error=f"{type(exc).__name__}: {exc}")
        raise
    with ctx.sessions.begin() as session:
        repo.finish_run(session, run_id, version=version_id, stats=report.model_dump(mode="json"))
    _write_report(report, ctx.settings.report_dir)
    return report


def _ingest(
    config: DomainConfig, domain_dir: Path, source: SourceSpec, ctx: IngestContext, *, force: bool
) -> tuple[IngestionReport, UUID]:
    limit, timeout = ctx.settings.max_source_bytes, ctx.settings.download_timeout_seconds
    data = acquire(source, domain_dir, ctx.blobs, max_bytes=limit, timeout=timeout)
    try:
        sha = validate(data, source, max_bytes=limit)
    except SourceError:
        _quarantine(ctx.blobs, data)
        raise

    parser = parsers.create(config.parser)
    with ctx.sessions.begin() as session:
        doc_id = repo.ensure_document(session, config.id, source.document, source.title)
        version_id = repo.version_id(doc_id, source.id)
        existing = repo.get_version(session, version_id)
        if existing is not None and existing.sha256 != sha:
            _quarantine(ctx.blobs, data)
            raise SourceError(
                f"source '{source.id}' changed since it was ingested (sha256 {existing.sha256} "
                f"-> {sha}). Versions are immutable: add the new file as a new source entry."
            )
        parser_version = _parser_version(parser.version, source)
        if existing is not None and existing.parser_version == parser_version and not force:
            previous = repo.last_successful_stats(session, version_id)
            try:
                if previous:
                    report = IngestionReport.model_validate(previous | {"status": "unchanged"})
                    return report, version_id
            except ValidationError:
                pass  # stats stored by an older version of the report: ingest again

    try:
        parsed = parser.parse(data, source.layout)
    except InvalidSourceError:
        _quarantine(ctx.blobs, data)
        raise
    ctx.blobs.put(blob_key(sha), data)

    blocks = prepare_blocks(parsed, source, config.normalisation)
    sections = extract_sections(blocks, config, version_id, source.heading_patterns)
    chunks = chunk_sections(sections, config)
    version = DocumentVersion(
        id=version_id,
        document_id=doc_id,
        source_id=source.id,
        version_label=source.version_label,
        valid_from=source.valid_from,
        valid_until=source.valid_until,
        source_url=source.url,
        sha256=sha,
        blob_key=blob_key(sha),
        retrieved_at=datetime.now(UTC),
    )
    with ctx.sessions.begin() as session:
        repo.save_version(
            session, version, _parser_version(parser.version, source), sections, chunks
        )
    report = build_report(
        config=config,
        source=source,
        sha256=sha,
        parsed=parsed,
        blocks=blocks,
        sections=sections,
        chunks=chunks,
    )
    return report, version_id


def _quarantine(blobs: BlobStore, data: bytes) -> None:
    if data:
        blobs.put(quarantine_key(sha256_of(data)), data)


def report_path(report_dir: Path, report: IngestionReport) -> Path:
    return report_dir / report.domain_id / f"{report.source_id}.md"


def _write_report(report: IngestionReport, report_dir: Path) -> None:
    path = report_path(report_dir, report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(report), encoding="utf-8")


def _parser_version(version: str, source: SourceSpec) -> str:
    """The parser's version plus the source's reading hints: changing either re-ingests."""
    hints = source.model_dump(include={"layout", "heading_patterns"}, exclude_defaults=True)
    if not hints:
        return version
    digest = hashlib.sha256(json.dumps(hints, sort_keys=True).encode()).hexdigest()[:8]
    return f"{version}+{digest}"
