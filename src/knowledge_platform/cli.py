"""The `kp` command line. Run `kp --help`."""

from pathlib import Path
from typing import Annotated, Any

import typer

from knowledge_platform.config import get_settings
from knowledge_platform.contracts import DomainConfig
from knowledge_platform.domains import DomainPackError, discover_domain_dirs, load_domain

app = typer.Typer(help="Knowledge platform command line.", no_args_is_help=True)
domains_app = typer.Typer(help="Inspect and validate domain packs.", no_args_is_help=True)
app.add_typer(domains_app, name="domains")


@domains_app.command("list")
def list_domains() -> None:
    """List the domain packs found in the domains directory."""
    root = get_settings().domains_dir
    for domain_dir in discover_domain_dirs(root):
        try:
            config = load_domain(domain_dir)
            typer.echo(f"{config.id:<24} {config.name} ({len(config.sources)} source(s))")
        except DomainPackError:
            typer.echo(f"{domain_dir.name:<24} INVALID (run `kp domains validate`)")


@domains_app.command("validate")
def validate_domains(
    domain_id: Annotated[str | None, typer.Argument(help="Only validate this domain.")] = None,
) -> None:
    """Validate domain packs. Exits non-zero if any pack is invalid."""
    root = get_settings().domains_dir
    domain_dirs = discover_domain_dirs(root)
    if domain_id is not None:
        domain_dirs = [d for d in domain_dirs if d.name == domain_id]
    if not domain_dirs:
        typer.echo(f"No domain packs found in {root}/", err=True)
        raise typer.Exit(1)

    failed = 0
    for domain_dir in domain_dirs:
        try:
            _check_plugins(load_domain(domain_dir))
            typer.echo(f"OK      {domain_dir.name}")
        except DomainPackError as exc:
            failed += 1
            typer.echo(f"FAILED  {exc}", err=True)
    raise typer.Exit(1 if failed else 0)


def _check_plugins(config: DomainConfig) -> None:
    from knowledge_platform.ingestion.parsers import parsers

    if config.parser not in parsers.names():
        known = ", ".join(parsers.names())
        raise DomainPackError(f"{config.id}: unknown parser '{config.parser}' (known: {known})")


def _load(domain_id: str) -> tuple[DomainConfig, Path]:
    domain_dir = get_settings().domains_dir / domain_id
    try:
        config = load_domain(domain_dir)
        _check_plugins(config)
    except DomainPackError as exc:
        typer.echo(f"FAILED  {exc}", err=True)
        raise typer.Exit(1) from None
    return config, domain_dir


@app.command()
def ingest(
    domain: Annotated[str, typer.Option(help="Domain id, e.g. _fixture.")],
    force: Annotated[bool, typer.Option(help="Re-ingest unchanged sources too.")] = False,
) -> None:
    """Ingest a domain's sources into the database and write a QA report per source."""
    from knowledge_platform.db.session import get_sessionmaker
    from knowledge_platform.ingestion.pipeline import IngestContext, ingest_domain, report_path
    from knowledge_platform.storage import LocalBlobStore

    config, domain_dir = _load(domain)
    settings = get_settings()
    ctx = IngestContext(get_sessionmaker(), LocalBlobStore(settings.blob_dir), settings)
    try:
        reports = ingest_domain(config, domain_dir, ctx, force=force)
    except Exception as exc:
        typer.echo(f"FAILED  {type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(1) from None
    for report in reports:
        sections = sum(report.sections_per_level.values())
        chunks = sum(report.chunks_per_role.values())
        typer.echo(
            f"{report.status.upper():<10} {report.source_id}: {report.page_count} pages, "
            f"{sections} sections, {chunks} chunks -> {report_path(settings.report_dir, report)}"
        )


@app.command()
def embed(domain: Annotated[str, typer.Option(help="Domain id, e.g. _fixture.")]) -> None:
    """Embed the domain's searchable chunks with the configured embedding model."""
    from knowledge_platform.db.session import get_sessionmaker
    from knowledge_platform.embedding import embedders
    from knowledge_platform.ingestion.embeddings import embed_domain

    config, _ = _load(domain)
    embedder = embedders.create(get_settings().embedder)

    def progress(done: int, total: int) -> None:
        typer.echo(f"  {done}/{total}")

    count = embed_domain(config.id, get_sessionmaker(), embedder, progress)
    typer.echo(f"EMBEDDED   {count} chunk(s) of {config.id} with {embedder.model_name}")


@app.command("download-llm")
def download_llm() -> None:
    """Download the local LLM's weights (GGUF) once into KP_LLM_MODELS_DIR."""
    from huggingface_hub import hf_hub_download

    settings = get_settings()
    path = Path(
        hf_hub_download(
            settings.llm_gguf_repo, settings.llm_gguf_file, local_dir=settings.llm_models_dir
        )
    )
    size_gb = path.stat().st_size / 1e9
    typer.echo(f"READY  {path} ({size_gb:.1f} GB); start it with `docker compose up -d llm`")


@app.command("eval")
def evaluate(
    domain: Annotated[str, typer.Option(help="Domain id, e.g. _fixture.")],
    split: Annotated[str, typer.Option(help="Dataset file evals/<split>.jsonl.")] = "dev",
    mode: Annotated[str, typer.Option(help="retrieval (no LLM), full or agent.")] = "retrieval",
    config: Annotated[
        Path | None,
        typer.Option(help="YAML of settings to override, e.g. `retrieval: {mode: vector}`."),
    ] = None,
    judge: Annotated[bool, typer.Option(help="Also grade answers with the LLM judge.")] = False,
    limit: Annotated[int | None, typer.Option(help="Only the first N cases.")] = None,
    resume: Annotated[
        bool,
        typer.Option(help="Continue an interrupted run: skip cases it already finished."),
    ] = False,
    gate: Annotated[
        bool,
        typer.Option(help="Check the release gates against the previous run; exit 1 on failure."),
    ] = False,
) -> None:
    """Evaluate a configuration on a domain's gold dataset; writes JSON + Markdown reports."""
    import os

    import yaml

    if config is not None:  # overrides apply to this process only
        overrides = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        for key, value in overrides.items():
            if isinstance(value, dict):  # nested settings: KP_RETRIEVAL__MODE etc.
                for sub_key, sub_value in value.items():
                    os.environ[f"KP_{key.upper()}__{sub_key.upper()}"] = str(sub_value)
            else:
                os.environ[f"KP_{key.upper()}"] = str(value)
        get_settings.cache_clear()

    import hashlib

    from knowledge_platform.contracts.evaluation import CaseResult, EvalMode
    from knowledge_platform.db.session import get_sessionmaker
    from knowledge_platform.embedding import embedders
    from knowledge_platform.evaluation.judge import Judge
    from knowledge_platform.evaluation.partial import PartialRun, ResumeError
    from knowledge_platform.evaluation.reports import write_run
    from knowledge_platform.evaluation.runner import DatasetError, load_dataset, run_eval
    from knowledge_platform.generation.llm import llms
    from knowledge_platform.generation.pipeline import AnswerPipeline
    from knowledge_platform.retrieval import HybridRetriever

    settings = get_settings()
    domain_config, domain_dir = _load(domain)
    try:
        cases, sha = load_dataset(domain_dir, split)
    except DatasetError as exc:
        typer.echo(f"FAILED  {exc}", err=True)
        raise typer.Exit(1) from None
    sessions = get_sessionmaker()
    llm = llms.create(settings.llm)
    embedder = embedders.create(settings.embedder)
    embedder.embed_query("warm-up")  # load the model now, not inside the first case's latency
    pipeline = AnswerPipeline(HybridRetriever(sessions, embedder), llm, settings)

    cases = cases[:limit]
    partial = PartialRun(
        settings.eval_dir / domain_config.id,
        split,
        mode,
        {
            "dataset_sha256": sha,
            "judge": judge,
            "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest() if config else None,
        },
    )
    finished: dict[str, CaseResult] = {}
    if resume:
        try:
            saved = partial.load()
        except ResumeError as exc:
            typer.echo(f"FAILED  {exc}", err=True)
            raise typer.Exit(1) from None
        wanted = {case.case_id for case in cases}
        # Failed cases run again: the error may have been the LLM server restarting.
        finished = {k: r for k, r in saved.items() if k in wanted and not r.error}
        typer.echo(f"  resuming: {len(finished)} of {len(cases)} case(s) already done")
    partial.start(finished)
    timings: list[float] = []
    todo = len(cases) - len(finished)

    def progress(number: int, total: int, result: CaseResult, seconds: float) -> None:
        partial.append(result)
        timings.append(seconds)
        left = todo - len(timings)
        eta = left * sum(timings) / len(timings)
        outcome = "ERROR" if result.error else (result.status or "retrieved")
        typer.echo(
            f"  [{number:>{len(str(total))}}/{total}] {result.case_id:<14} {outcome:<12}"
            f" {seconds:6.1f}s  ETA {int(eta // 60)}m{int(eta % 60):02d}s"
        )

    run = run_eval(
        cases,
        domain_config,
        pipeline,
        sessions,
        split=split,
        mode=EvalMode(mode),
        dataset_sha256=sha,
        judge=Judge(llm) if judge else None,
        progress=progress,
        done=finished,
    )
    json_path, md_path = write_run(run, settings.eval_dir / domain_config.id)
    partial.remove()
    for name, value in run.aggregate.items():
        if not name.startswith("latency"):
            typer.echo(f"  {name:<28} {value:.3f}")
    typer.echo(f"EVALUATED  {run.case_count} case(s) -> {md_path} and {json_path.name}")
    if gate:
        from knowledge_platform.evaluation.reports import load_run

        earlier = sorted(
            p for p in json_path.parent.glob(f"*-{split}-{mode}.json") if p != json_path
        )
        _check_gates(run, domain_dir, load_run(earlier[-1]) if earlier else None)


@app.command("eval-compare")
def eval_compare(
    before: Annotated[Path, typer.Argument(help="Earlier run (JSON).")],
    after: Annotated[Path, typer.Argument(help="Later run (JSON).")],
) -> None:
    """Compare two evaluation runs side by side (Markdown on stdout)."""
    from knowledge_platform.evaluation.reports import compare, load_run

    typer.echo(compare(load_run(before), load_run(after)))


@app.command()
def purge(
    older_than_days: Annotated[
        int | None, typer.Option(help="Default: KP_RETENTION_DAYS.", min=1)
    ] = None,
) -> None:
    """Delete conversations and review requests past the retention period."""
    from knowledge_platform.chat.retention import purge as purge_old
    from knowledge_platform.db.session import get_sessionmaker

    days = older_than_days or get_settings().retention_days
    deleted = purge_old(get_sessionmaker(), days)
    typer.echo(
        f"PURGED  {deleted['conversations']} conversation(s), "
        f"{deleted['review_requests']} review request(s) older than {days} days"
    )


release_app = typer.Typer(help="Corpus releases: what a domain answers from (blueprint §20.3).")
app.add_typer(release_app, name="release")


@release_app.command("create")
def release_create(
    domain: Annotated[str, typer.Option(help="Domain id.")],
    label: Annotated[str, typer.Option(help="Release label, e.g. 2026-12-17.")],
    notes: Annotated[str, typer.Option(help="Reviewer, eval report, reason.")] = "",
) -> None:
    """Draft a release of the domain's current document versions."""
    from knowledge_platform import releases
    from knowledge_platform.db.session import get_sessionmaker

    try:
        info = releases.create(
            get_sessionmaker(),
            domain,
            label,
            embedding_model=get_settings().embedding_model,
            notes=notes,
        )
    except releases.ReleaseError as exc:
        typer.echo(f"FAILED  {exc}", err=True)
        raise typer.Exit(1) from None
    count = len(info.manifest["versions"])
    typer.echo(f"DRAFTED  {domain} release {label} ({count} document version(s))")


@release_app.command("publish")
def release_publish(
    domain: Annotated[str, typer.Option(help="Domain id.")],
    label: Annotated[str, typer.Option(help="Release label.")],
) -> None:
    """Answer from this release from now on (the previous one is retired)."""
    _release_action(lambda r, s: r.publish(s, domain, label), "PUBLISHED")


@release_app.command("rollback")
def release_rollback(domain: Annotated[str, typer.Option(help="Domain id.")]) -> None:
    """Re-publish the previously published release."""
    _release_action(lambda r, s: r.rollback(s, domain), "ROLLED BACK TO")


@release_app.command("list")
def release_list(domain: Annotated[str, typer.Option(help="Domain id.")]) -> None:
    from knowledge_platform import releases
    from knowledge_platform.db.session import get_sessionmaker

    for info in releases.list_releases(get_sessionmaker(), domain):
        labels = ", ".join(v["version_label"] for v in info.manifest.get("versions", []))
        published = f", published {info.published_at:%Y-%m-%d %H:%M}" if info.published_at else ""
        typer.echo(f"{info.status:<10} {info.label}  [{labels}]{published}")


def _release_action(action: Any, verb: str) -> None:
    from knowledge_platform import releases
    from knowledge_platform.db.session import get_sessionmaker

    try:
        info = action(releases, get_sessionmaker())
    except releases.ReleaseError as exc:
        typer.echo(f"FAILED  {exc}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"{verb}  {info.label}")


@app.command("eval-gate")
def eval_gate(
    run: Annotated[Path, typer.Argument(help="Evaluation run (JSON) of a release candidate.")],
    baseline: Annotated[
        Path | None, typer.Option(help="Previous release's run, for the latency check.")
    ] = None,
) -> None:
    """Check a run against the domain's release gates (evals/gates.yaml); exit 1 if it fails."""
    from knowledge_platform.evaluation.reports import load_run

    candidate = load_run(run)
    _, domain_dir = _load(candidate.domain_id)
    _check_gates(candidate, domain_dir, load_run(baseline) if baseline else None)


def _check_gates(candidate: Any, domain_dir: Path, baseline: Any) -> None:
    from knowledge_platform.evaluation.gates import check, load_gates

    gates_file = domain_dir / "evals" / "gates.yaml"
    if not gates_file.is_file():
        typer.echo(f"FAILED  {gates_file} missing: no release without documented gates", err=True)
        raise typer.Exit(1)
    failures = check(candidate, load_gates(gates_file), baseline)
    against = f" (baseline {baseline.run_id})" if baseline else ""
    for failure in failures:
        typer.echo(f"GATE    {failure}", err=True)
    if failures:
        typer.echo(f"FAILED  {candidate.run_id}: {len(failures)} gate(s)", err=True)
        raise typer.Exit(1)
    typer.echo(f"PASSED  {candidate.run_id}{against}")


structured_app = typer.Typer(help="Structured datasets of a domain pack (blueprint §12.3).")
app.add_typer(structured_app, name="structured")


@structured_app.command("extract")
def structured_extract(
    domain: Annotated[str, typer.Option(help="Domain id.")],
    dataset: Annotated[str, typer.Option(help="Dataset name (structured/<name>.yaml).")],
) -> None:
    """Fill a dataset's rows from its source tables; the file becomes a draft for review."""
    from knowledge_platform.db.session import get_sessionmaker
    from knowledge_platform.storage.local import LocalBlobStore
    from knowledge_platform.structured import datasets as ds

    config, domain_dir = _load(domain)
    try:
        found = ds.load_datasets(domain_dir)
        if dataset not in found:
            raise ds.DatasetError(f"no structured/{dataset}.yaml in {domain_dir}")
        blobs = LocalBlobStore(get_settings().blob_dir)
        updated, report = ds.extract(found[dataset], config, get_sessionmaker(), blobs)
    except ds.DatasetError as exc:
        typer.echo(f"FAILED  {exc}", err=True)
        raise typer.Exit(1) from None
    path = ds.save_dataset(domain_dir, updated)
    for problem in report.problems:
        typer.echo(f"CHECK   {problem}", err=True)
    typer.echo(
        f"EXTRACTED  {report.rows} row(s) -> {path} (draft); {report.confirmed} confirmed "
        f"against the page text, {len(report.problems)} to check"
    )


@structured_app.command("load")
def structured_load(domain: Annotated[str, typer.Option(help="Domain id.")]) -> None:
    """Write the domain's datasets to the database (only approved rows are ever used)."""
    from knowledge_platform.db.session import get_sessionmaker
    from knowledge_platform.structured import datasets as ds

    config, domain_dir = _load(domain)
    try:
        found = ds.load_datasets(domain_dir)
        counts = ds.load(found, config, get_sessionmaker())
    except ds.DatasetError as exc:
        typer.echo(f"FAILED  {exc}", err=True)
        raise typer.Exit(1) from None
    for name, count in counts.items():
        typer.echo(f"LOADED  {name}: {count} row(s), {found[name].review_status}")


if __name__ == "__main__":
    app()
