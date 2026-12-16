import uuid
from pathlib import Path

import pytest

from knowledge_platform.contracts import DomainConfig
from knowledge_platform.domains import load_domain
from knowledge_platform.ingestion.normalisation import Block

VERSION_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@pytest.fixture
def fixture_domain(domains_dir: Path) -> DomainConfig:
    return load_domain(domains_dir / "_fixture")


@pytest.fixture
def cao_domain(domains_dir: Path) -> DomainConfig:
    return load_domain(domains_dir / "cao_ziekenhuizen")


def blocks(text: str, page: int = 1) -> list[Block]:
    return [Block(page, line) for line in text.strip().splitlines()]
