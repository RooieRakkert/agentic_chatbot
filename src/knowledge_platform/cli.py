"""The `kp` command line. Run `kp --help`."""

from pathlib import Path
from typing import Annotated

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


if __name__ == "__main__":
    app()
