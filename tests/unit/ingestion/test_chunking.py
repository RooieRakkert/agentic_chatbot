import pytest

from knowledge_platform.contracts import ChunkRole, DomainConfig
from knowledge_platform.ingestion.chunking import (
    approx_tokens,
    chunk_sections,
    split_lines,
    window_chunks,
)
from knowledge_platform.ingestion.normalisation import Block
from knowledge_platform.ingestion.structure import extract_sections
from tests.unit.ingestion.conftest import VERSION_ID, blocks

CAO_TEXT = """
Hoofdstuk 8
Overwerk
Artikel 8.1
Definitie
Inleidende zin.
1.
Onder overwerk wordt verstaan: extra arbeid.
2.
Vergoeding volgt achteraf.
"""


def test_parent_and_child_chunks(cao_domain: DomainConfig) -> None:
    sections = extract_sections(blocks(CAO_TEXT), cao_domain, VERSION_ID)
    chunks = chunk_sections(sections, cao_domain)
    parents = [c for c in chunks if c.role == ChunkRole.PARENT]
    children = [c for c in chunks if c.role == ChunkRole.CHILD]

    assert len(parents) == 1
    assert parents[0].text.splitlines()[0] == "Hoofdstuk 8 Overwerk \u203a Artikel 8.1 Definitie"
    assert "Lid 2\nVergoeding volgt achteraf." in parents[0].text
    # The article's intro text and each lid are children of the article chunk.
    assert [c.text.splitlines()[-1] for c in children] == [
        "Inleidende zin.",
        "Onder overwerk wordt verstaan: extra arbeid.",
        "Vergoeding volgt achteraf.",
    ]
    assert {c.parent_chunk_id for c in children} == {parents[0].id}
    path = "Hoofdstuk 8 Overwerk \u203a Artikel 8.1 Definitie \u203a Lid 2"
    assert children[2].text.startswith(path)
    assert all(c.domain_id == "cao_ziekenhuizen" for c in chunks)


def test_tables_are_chunks_of_their_own(fixture_domain: DomainConfig) -> None:
    table = "| Size | Fee |\n|---|---|\n" + "\n".join(f"| Plot {i} | {i} |" for i in range(40))
    items = [
        Block(1, "PART I - Membership"),
        Block(1, "Rule A1. Fees"),
        Block(1, "The fee depends on the plot."),
        Block(1, table, is_table=True),
    ]
    part, rule, table_section = extract_sections(items, fixture_domain, VERSION_ID)
    chunks = chunk_sections([part, rule, table_section], fixture_domain)
    (part_chunk,) = [c for c in chunks if c.role == ChunkRole.PARENT]
    (rule_chunk,) = [c for c in chunks if c.section_id == rule.id]
    table_chunks = [c for c in chunks if c.section_id == table_section.id]

    assert "| Plot 39 | 39 |" in part_chunk.text  # the parent has everything
    assert "| Size |" not in rule_chunk.text
    assert len(table_chunks) > 1  # split to the 60-token budget, header in each piece
    assert all("| Size | Fee |\n|---|---|" in c.text for c in table_chunks)
    assert {c.parent_chunk_id for c in [rule_chunk, *table_chunks]} == {part_chunk.id}


def test_ids_are_deterministic(cao_domain: DomainConfig) -> None:
    sections = extract_sections(blocks(CAO_TEXT), cao_domain, VERSION_ID)
    first = chunk_sections(sections, cao_domain)
    assert [c.id for c in first] == [c.id for c in chunk_sections(sections, cao_domain)]


def test_split_lines_repeats_header_and_respects_budget() -> None:
    header = "| a | b |\n|---|---|"
    rows = "\n".join(f"| row {i} | {i * 100} |" for i in range(30))
    pieces = split_lines(f"{header}\n{rows}", max_tokens=40, keep_header=2)
    assert len(pieces) > 1
    assert all(piece.startswith(header) for piece in pieces)
    assert all(approx_tokens(piece) <= 40 for piece in pieces)
    assert sum(piece.count("| row") for piece in pieces) == 30


def test_split_lines_splits_a_single_long_line_on_words() -> None:
    pieces = split_lines("word " * 100, max_tokens=20)
    assert len(pieces) > 1
    assert " ".join(pieces).split() == ["word"] * 100


def test_window_chunks_baseline() -> None:
    text = " ".join(str(i) for i in range(10))
    assert window_chunks(text, size=4, overlap=1) == ["0 1 2 3", "3 4 5 6", "6 7 8 9"]
    with pytest.raises(ValueError):
        window_chunks(text, size=4, overlap=4)
