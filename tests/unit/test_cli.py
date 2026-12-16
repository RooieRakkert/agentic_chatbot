import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from knowledge_platform.cli import app
from knowledge_platform.config import get_settings

runner = CliRunner()


@pytest.fixture
def use_domains_dir(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[Path], None]]:
    """Point the CLI at another domains directory for one test."""

    def _use(path: Path) -> None:
        monkeypatch.setenv("KP_DOMAINS_DIR", str(path))
        get_settings.cache_clear()

    yield _use
    get_settings.cache_clear()


def test_validate_shipped_domains(
    use_domains_dir: Callable[[Path], None], domains_dir: Path
) -> None:
    use_domains_dir(domains_dir)
    result = runner.invoke(app, ["domains", "validate"])
    assert result.exit_code == 0, result.output
    assert "OK      cao_ziekenhuizen" in result.output
    assert "OK      _fixture" in result.output


def test_validate_reports_invalid_pack(
    use_domains_dir: Callable[[Path], None], tmp_path: Path
) -> None:
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "domain.yaml").write_text("id: broken\n")
    use_domains_dir(tmp_path)
    result = runner.invoke(app, ["domains", "validate"])
    assert result.exit_code == 1
    assert "FAILED" in result.output


def test_list_domains(use_domains_dir: Callable[[Path], None], domains_dir: Path) -> None:
    use_domains_dir(domains_dir)
    result = runner.invoke(app, ["domains", "list"])
    assert result.exit_code == 0
    assert "cao_ziekenhuizen" in result.output


def test_validate_rejects_unknown_parser(
    use_domains_dir: Callable[[Path], None], domains_dir: Path, tmp_path: Path
) -> None:
    pack = tmp_path / "_fixture"
    shutil.copytree(domains_dir / "_fixture", pack)
    config = pack / "domain.yaml"
    config.write_text(config.read_text().replace("parser: text", "parser: docx"))
    use_domains_dir(tmp_path)
    result = runner.invoke(app, ["domains", "validate"])
    assert result.exit_code == 1
    assert "unknown parser 'docx'" in result.output
