from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def domains_dir() -> Path:
    return REPO_ROOT / "domains"
