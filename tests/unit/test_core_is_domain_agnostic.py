"""Rule R1: the core package must not mention any domain. Runs in CI on every PR."""

import tomllib
from pathlib import Path

from tests.conftest import REPO_ROOT

SRC = REPO_ROOT / "src"


def forbidden_words() -> list[str]:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    words: list[str] = pyproject["tool"]["knowledge_platform"]["forbidden_domain_words"]
    return words


def test_src_contains_no_domain_words() -> None:
    words = forbidden_words()
    violations = []
    for path in sorted(SRC.rglob("*")):
        if not path.is_file() or path.suffix not in {".py", ".yaml", ".yml", ".mako", ".txt"}:
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            hits = [word for word in words if word in line.lower()]
            if hits:
                where = Path(path).relative_to(REPO_ROOT)
                violations.append(f"{where}:{line_no}: {', '.join(hits)} -> {line.strip()}")

    assert not violations, (
        "Domain words found in src/ (rule R1: move domain knowledge to domains/<id>/):\n"
        + "\n".join(violations)
    )
