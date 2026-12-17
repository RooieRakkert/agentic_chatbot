"""Load and validate domain packs (`domains/<id>/domain.yaml`)."""

from pathlib import Path

import yaml
from pydantic import ValidationError

from knowledge_platform.contracts import DomainConfig
from knowledge_platform.contracts.structured import DatasetSummary
from knowledge_platform.structured.datasets import DatasetError, load_datasets

DOMAIN_FILE = "domain.yaml"
VOCABULARY_FILE = "vocabulary.yaml"  # optional synonyms for lexical search


class DomainPackError(Exception):
    """A domain pack is missing or invalid. The message is meant for humans."""


def discover_domain_dirs(root: Path) -> list[Path]:
    """All folders under `root` that contain a domain.yaml, sorted by name."""
    return sorted(path.parent for path in root.glob(f"*/{DOMAIN_FILE}"))


def load_domain(domain_dir: Path) -> DomainConfig:
    """Parse and validate one domain pack. Raises DomainPackError with readable details."""
    config_path = domain_dir / DOMAIN_FILE
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DomainPackError(f"{config_path}: file not found") from None
    except yaml.YAMLError as exc:
        raise DomainPackError(f"{config_path}: invalid YAML\n  {exc}") from None

    if not isinstance(raw, dict):
        raise DomainPackError(f"{config_path}: expected a mapping at the top level")
    vocabulary_path = domain_dir / VOCABULARY_FILE
    if vocabulary_path.is_file():
        try:
            raw["vocabulary"] = yaml.safe_load(vocabulary_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise DomainPackError(f"{vocabulary_path}: invalid YAML\n  {exc}") from None

    try:
        raw["datasets"] = [DatasetSummary.of(d) for d in load_datasets(domain_dir).values()]
    except DatasetError as exc:
        raise DomainPackError(str(exc)) from None
    try:
        config = DomainConfig.model_validate(raw)
    except ValidationError as exc:
        raise DomainPackError(f"{config_path}:\n{_format_errors(exc)}") from None

    if config.id != domain_dir.name:
        raise DomainPackError(
            f"{config_path}: id '{config.id}' must match the folder name '{domain_dir.name}'"
        )
    for source in config.sources:
        if source.path is not None and not (domain_dir / source.path).is_file():
            raise DomainPackError(
                f"{config_path}: source '{source.id}' points to missing file '{source.path}'"
            )
    return config


def _format_errors(exc: ValidationError) -> str:
    """One line per problem, e.g. `  - sources.0.valid_from: Input should be a valid date`."""
    lines = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"]) or "(root)"
        lines.append(f"  - {location}: {error['msg']}")
    return "\n".join(lines)
