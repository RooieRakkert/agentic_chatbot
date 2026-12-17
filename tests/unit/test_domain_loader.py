from collections.abc import Callable
from pathlib import Path

import pytest

from knowledge_platform.domains import DomainPackError, discover_domain_dirs, load_domain

VALID_YAML = """\
id: {id}
name: Test
language: en
description: A test domain.
scope: [Everything about tests]
disclaimer: Not real.
sources:
  - id: v1
    document: doc
    title: Test doc
    url: https://example.org/doc
    download_url: https://example.org/doc.txt
    version_label: "1"
    valid_from: 2024-01-01
hierarchy:
  - name: part
    display_name: Part
    heading_pattern: '^Part (?P<label>\\d+)$'
parser: text
"""


DUPLICATE_LEVEL = """\
  - name: part
    display_name: Again
    heading_pattern: '(?P<label>x)'
"""


def write_pack(root: Path, domain_id: str = "demo", content: str | None = None) -> Path:
    pack = root / domain_id
    pack.mkdir()
    (pack / "domain.yaml").write_text(content or VALID_YAML.format(id=domain_id))
    return pack


SOURCE_START = "    valid_from: 2024-01-01\n"


def test_shipped_packs_are_valid(domains_dir: Path) -> None:
    configs = [load_domain(d) for d in discover_domain_dirs(domains_dir)]
    assert {c.id for c in configs} >= {"cao_ziekenhuizen", "geneesmiddelenreclame", "_fixture"}


def test_fixture_differs_structurally_from_real_domain(domains_dir: Path) -> None:
    """R5: the fixture only proves extensibility if it is not a copy of the real domain."""
    real = load_domain(domains_dir / "cao_ziekenhuizen")
    fixture = load_domain(domains_dir / "_fixture")
    assert {h.name for h in real.hierarchy}.isdisjoint(h.name for h in fixture.hierarchy)
    assert real.language != fixture.language


def test_valid_pack_loads(tmp_path: Path) -> None:
    config = load_domain(write_pack(tmp_path))
    assert config.id == "demo"
    assert config.sources[0].valid_until is None


@pytest.mark.parametrize(
    ("edit", "expected_message"),
    [
        (lambda y: y.replace("valid_from: 2024-01-01", "valid_from: someday"), "valid_from"),
        (lambda y: y.replace("parser: text\n", ""), "parser: Field required"),
        (lambda y: y + "colour: blue\n", "colour: Extra inputs are not permitted"),
        (lambda y: y.replace("(?P<label>\\d+)", "\\d+"), "named group `(?P<label>...)`"),
        (lambda y: y.replace("(?P<label>\\d+)", "(?P<label>[)"), "not a valid regular expression"),
        (lambda y: y.replace("parser:", DUPLICATE_LEVEL + "parser:"), "duplicate hierarchy level"),
        (lambda y: y.replace("name: part", "name: table"), "reserved by the core: table"),
        (lambda y: y + "chunking: {child_level: rule}\n", "chunking.child_level 'rule'"),
        (lambda y: y + "normalisation: {drop_line_patterns: ['[']}\n", "not a valid regular"),
        (lambda y: y + "retrieval: {colour: blue}\n", "colour"),
        (lambda y: y + "retrieval: {k: many}\n", "k"),
        (lambda y: y + "enabled_tools: [shell]\n", "unknown tool(s): shell"),
        (lambda y: y + "intents: [question, handoff]\n", "'handoff' needs enabled_tools"),
        (
            lambda y: y.replace(SOURCE_START, SOURCE_START + "    heading_patterns: {x: null}\n"),
            "heading_patterns for unknown level(s): x",
        ),
        (
            lambda y: y.replace(SOURCE_START, SOURCE_START + "    heading_patterns: {part: x}\n"),
            "heading_patterns.part: needs a named group",
        ),
    ],
    ids=[
        "bad-date",
        "missing-field",
        "unknown-field",
        "no-label-group",
        "bad-regex",
        "dup-level",
        "reserved-level",
        "unknown-chunk-level",
        "bad-drop-pattern",
        "unknown-retrieval-key",
        "bad-retrieval-value",
        "unknown-tool",
        "intent-without-tool",
        "override-unknown-level",
        "override-without-label",
    ],
)
def test_invalid_pack_gives_readable_error(
    edit: Callable[[str], str], expected_message: str, tmp_path: Path
) -> None:
    pack = write_pack(tmp_path, content=edit(VALID_YAML.format(id="demo")))
    with pytest.raises(DomainPackError) as excinfo:
        load_domain(pack)
    assert expected_message in str(excinfo.value)
    assert "domain.yaml" in str(excinfo.value)


def test_vocabulary_file_is_loaded_and_checked(tmp_path: Path) -> None:
    pack = write_pack(tmp_path)
    (pack / "vocabulary.yaml").write_text("synonyms:\n  - [holiday, leave]\n")
    assert load_domain(pack).vocabulary.synonyms == [["holiday", "leave"]]

    (pack / "vocabulary.yaml").write_text("synonyms:\n  - [alone]\n")
    with pytest.raises(DomainPackError, match="at least two terms"):
        load_domain(pack)


def test_id_must_match_folder(tmp_path: Path) -> None:
    pack = write_pack(tmp_path, "demo", VALID_YAML.format(id="other"))
    with pytest.raises(DomainPackError, match="must match the folder name"):
        load_domain(pack)


def test_missing_shipped_source_file(tmp_path: Path) -> None:
    content = VALID_YAML.format(id="demo").replace(
        "    version_label", "    path: missing.txt\n    version_label"
    )
    with pytest.raises(DomainPackError, match=r"missing file 'missing\.txt'"):
        load_domain(write_pack(tmp_path, content=content))


def test_missing_and_malformed_files(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(DomainPackError, match="file not found"):
        load_domain(tmp_path / "empty")
    with pytest.raises(DomainPackError, match="invalid YAML"):
        load_domain(write_pack(tmp_path, content="id: [unclosed"))


def test_only_the_fixture_pack_is_test_only(domains_dir: Path) -> None:
    configs = [load_domain(d) for d in discover_domain_dirs(domains_dir)]
    assert {c.id for c in configs if c.test_only} == {"_fixture"}


CALCULATOR = """\
enabled_tools: [search_knowledge, calculate]
calculators:
  - name: total
    description: Price for a size and a count.
    inputs:
      - {name: size, description: size, type: key}
      - {name: count, description: how many, type: integer, minimum: 1}
    parameters:
      - {name: price, dataset: prices, key_from_input: size}
    formula: price * count
    result_unit: EUR
"""
DATASET = """\
dataset: prices
topic: prices
description: Price per size.
provision_type: table_value
review_status: {status}
{reviewer}rows:
  - {{key: S, value: 10, source: "part:1", source_ref: "p. 1", extraction_method: manual}}
"""


def test_calculators_and_datasets_are_loaded_and_checked(tmp_path: Path) -> None:
    pack = write_pack(tmp_path, content=VALID_YAML.format(id="demo") + CALCULATOR)
    with pytest.raises(DomainPackError, match="unknown dataset 'prices'"):
        load_domain(pack)

    (pack / "structured").mkdir()
    dataset = pack / "structured" / "prices.yaml"
    dataset.write_text(DATASET.format(status="approved", reviewer=""))
    with pytest.raises(DomainPackError, match="needs reviewed_by"):
        load_domain(pack)

    dataset.write_text(DATASET.format(status="draft", reviewer=""))
    config = load_domain(pack)
    assert config.calculators[0].name == "total"
    assert config.datasets[0].dataset == "prices"
    assert config.datasets[0].review_status == "draft"

    (pack / "structured" / "other.yaml").write_text(DATASET.format(status="draft", reviewer=""))
    with pytest.raises(DomainPackError, match="must match the file name"):
        load_domain(pack)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("formula: price * count", "formula: price * size"), "key inputs"),
        (("formula: price * count", "formula: price * vat"), "unknown names"),
        (("formula: price * count", "formula: __import__('os')"), "not allowed"),
        (("key_from_input: size", "key_from_input: colour"), "unknown input 'colour'"),
        (("[search_knowledge, calculate]", "[search_knowledge]"), None),
    ],
)
def test_calculator_definitions_are_validated(
    tmp_path: Path, change: tuple[str, str], message: str | None
) -> None:
    content = VALID_YAML.format(id="demo") + CALCULATOR.replace(*change)
    pack = write_pack(tmp_path, content=content)
    (pack / "structured").mkdir()
    (pack / "structured" / "prices.yaml").write_text(DATASET.format(status="draft", reviewer=""))
    if message is None:  # calculators without the tool are allowed (not offered to the agent)
        load_domain(pack)
        return
    with pytest.raises(DomainPackError, match=message):
        load_domain(pack)


def test_calculate_tool_needs_calculators(tmp_path: Path) -> None:
    content = VALID_YAML.format(id="demo") + "enabled_tools: [search_knowledge, calculate]\n"
    with pytest.raises(DomainPackError, match="no calculators"):
        load_domain(write_pack(tmp_path, content=content))
