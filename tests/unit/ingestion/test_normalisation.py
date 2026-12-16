import pytest

from knowledge_platform.contracts import (
    NormalisationConfig,
    ParsedDocument,
    ParsedElement,
    ParsedPage,
    SourceSpec,
)
from knowledge_platform.ingestion.normalisation import clean_line, normalise_text, prepare_blocks

SOURCE = SourceSpec(
    id="v1",
    document="doc",
    title="Doc",
    url="https://example.org/doc",
    path="doc.pdf",
    version_label="1",
    valid_from="2025-01-01",  # type: ignore[arg-type]
    skip_pages=["2"],  # type: ignore[list-item]
)


def page(number: int, *texts: str) -> ParsedPage:
    return ParsedPage(number=number, elements=[ParsedElement(kind="text", text=t) for t in texts])


@pytest.mark.parametrize(
    "line",
    [
        "Niet meer dan 43 nachtdiensten per 16 weken, tenzij de werknemer instemt.",
        "Een toeslag van 22% (of 47,5%) per 1 februari 2025, uiterlijk 31-01-2027.",
        "Het bedrag is € 2.253,60 bruto; niet € 2.185,99.",
        "artikel 7:668a BW, lid 2 sub a tot en met c, uitgezonderd 4.3a",
        "1. De werkgever kan, mits schriftelijk, ten hoogste één week schorsen.",
    ],
)
def test_legal_qualifiers_numbers_and_dates_survive(line: str) -> None:
    assert clean_line(line) == line
    assert normalise_text([line]) == line


def test_clean_line_replaces_typography_only() -> None:
    assert clean_line("  de betre\ufb00ende\u00a0  geﬁnancierde\tzorg ") == (
        "de betreffende gefinancierde zorg"
    )
    assert clean_line("m² en ½") == "m² en ½"  # not NFKC


def test_prepare_blocks_skips_pages_drops_headers_and_keeps_tables() -> None:
    table = ParsedElement(kind="table", text="| a | b |\n|---|---|\n| 1 | 2 |", rows=[["a", "b"]])
    parsed = ParsedDocument(
        pages=[
            page(1, "Handbook 2025 / 1\nFirst line"),
            page(2, "Table of contents"),
            ParsedPage(number=3, elements=[table]),
        ],
        parser_name="t",
        parser_version="1",
    )
    rules = NormalisationConfig(drop_line_patterns=[r"^Handbook \d{4} / \d+$"])
    result = prepare_blocks(parsed, SOURCE, rules)
    assert [(b.page, b.text, b.is_table) for b in result] == [
        (1, "First line", False),
        (3, table.text, True),
    ]


def test_dehyphenation_joins_but_keeps_the_hyphen() -> None:
    parsed = ParsedDocument(
        pages=[page(1, "Van cao-\npartijen over arbeids- \nen rusttijden. Zie Cao-\nZiekenhuizen")],
        parser_name="t",
        parser_version="1",
    )
    lines = [b.text for b in prepare_blocks(parsed, SOURCE, NormalisationConfig())]
    assert lines == ["Van cao-partijen over arbeids-", "en rusttijden. Zie Cao-", "Ziekenhuizen"]


def test_normalise_text_reflows_but_keeps_list_items() -> None:
    lines = [
        "De werknemer heeft recht op",
        "verlof indien:",
        "a.",
        "hij ziek is;",
        "•",
        "of zwanger is.",
        "Daarna volgt een nieuwe",
        "zin.",
    ]
    assert normalise_text(lines) == (
        "De werknemer heeft recht op verlof indien:\n"
        "a. hij ziek is;\n"
        "• of zwanger is.\n"
        "Daarna volgt een nieuwe zin."
    )
