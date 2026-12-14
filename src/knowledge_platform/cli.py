"""The `kp` command line. Run `kp --help`."""

from typing import Annotated

import typer

from knowledge_platform.config import get_settings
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
            load_domain(domain_dir)
            typer.echo(f"OK      {domain_dir.name}")
        except DomainPackError as exc:
            failed += 1
            typer.echo(f"FAILED  {exc}", err=True)
    raise typer.Exit(1 if failed else 0)


if __name__ == "__main__":
    app()
