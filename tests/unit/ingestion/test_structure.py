from knowledge_platform.contracts import DomainConfig, Section
from knowledge_platform.ingestion.normalisation import Block
from knowledge_platform.ingestion.structure import extract_sections
from tests.unit.ingestion.conftest import VERSION_ID, blocks

FIXTURE_TEXT = """
Greenfield Handbook
PART I - Membership
Rule A1. Joining
Anyone may join.
Rule A2. Fees
The fee is 30 EUR.
PART II - Using the garden
Rule B1. Opening hours
Open from 07:00.
"""

CAO_TEXT = """
Hoofdstuk 3
De arbeidsovereenkomst,
wettelijke vereisten
3.1
De arbeidsovereenkomst
Artikel 3.1.2
Duur van de arbeidsovereenkomst
1.
De arbeidsovereenkomst wordt als regel aangegaan voor onbepaalde tijd.
2.
Bij een arbeidsovereenkomst voor bepaalde tijd dient de reden
te worden vermeld.
Bijlage A
Statuut Sociaal Beleid
Tekst van de bijlage.
"""


def tree(sections: list[Section]) -> list[tuple[str, str | None, str | None, str | None]]:
    by_id = {s.id: s for s in sections}
    return [
        (s.level, s.label, s.title, by_id[s.parent_id].label if s.parent_id else None)
        for s in sections
    ]


def test_fixture_domain_structure(fixture_domain: DomainConfig) -> None:
    sections = extract_sections(blocks(FIXTURE_TEXT), fixture_domain, VERSION_ID)
    assert tree(sections) == [
        ("preamble", None, None, None),
        ("part", "I", "Membership", None),
        ("rule", "A1", "Joining", "I"),
        ("rule", "A2", "Fees", "I"),
        ("part", "II", "Using the garden", None),
        ("rule", "B1", "Opening hours", "II"),
    ]
    assert sections[0].normalised_text == "Greenfield Handbook"
    assert sections[3].normalised_text == "The fee is 30 EUR."
    assert [s.position for s in sections] == list(range(6))


def test_cao_structure_titles_on_next_line_and_sibling_depths(cao_domain: DomainConfig) -> None:
    sections = extract_sections(blocks(CAO_TEXT), cao_domain, VERSION_ID)
    assert tree(sections) == [
        ("chapter", "3", "De arbeidsovereenkomst, wettelijke vereisten", None),
        ("subchapter", "3.1", "De arbeidsovereenkomst", "3"),
        ("article", "3.1.2", "Duur van de arbeidsovereenkomst", "3.1"),
        ("paragraph", "1", None, "3.1.2"),
        ("paragraph", "2", None, "3.1.2"),
        ("appendix", "A", "Statuut Sociaal Beleid", None),  # depth 0: closes chapter 3
    ]
    assert sections[4].normalised_text == (
        "Bij een arbeidsovereenkomst voor bepaalde tijd dient de reden te worden vermeld."
    )
    assert sections[4].raw_text.count("\n") == 1


def test_ids_are_deterministic_and_duplicates_disambiguated(fixture_domain: DomainConfig) -> None:
    text = FIXTURE_TEXT + "Rule B1. Opening hours\nAgain.\n"
    first = extract_sections(blocks(text), fixture_domain, VERSION_ID)
    second = extract_sections(blocks(text), fixture_domain, VERSION_ID)
    assert [s.id for s in first] == [s.id for s in second]
    assert len({s.id for s in first}) == len(first)


def test_page_ranges_cover_the_subtree(fixture_domain: DomainConfig) -> None:
    pages = [Block(1, "PART I - One"), Block(2, "Rule A1. X"), Block(3, "text"), Block(4, "more")]
    part, rule = extract_sections(pages, fixture_domain, VERSION_ID)
    assert (part.page_start, part.page_end) == (1, 4)
    assert (rule.page_start, rule.page_end) == (2, 4)


def test_tables_become_child_sections(fixture_domain: DomainConfig) -> None:
    table = "| Size | Fee |\n|---|---|\n| Small | 30 |"
    items = [Block(1, "Rule A1. Fees"), Block(1, table, is_table=True), Block(1, "After.")]
    rule, section = extract_sections(items, fixture_domain, VERSION_ID)
    assert (section.level, section.label, section.parent_id) == ("table", "1", rule.id)
    assert section.normalised_text == table
    assert rule.normalised_text == "After."


def test_source_heading_patterns_replace_or_switch_off_levels(
    fixture_domain: DomainConfig,
) -> None:
    text = "1.\nMembership\nRule A1. Joining\nAnyone may join.\nPART I - Not a heading here"
    overrides = {"part": r"^(?P<label>\d+)\.$"}
    sections = extract_sections(blocks(text), fixture_domain, VERSION_ID, overrides)
    assert [(s.level, s.label) for s in sections] == [("part", "1"), ("rule", "A1")]
    assert "PART I - Not a heading here" in sections[1].normalised_text

    switched_off = extract_sections(blocks(text), fixture_domain, VERSION_ID, {"rule": None})
    assert [s.level for s in switched_off] == ["preamble", "part"]


def test_margin_titles_come_only_from_notes(fixture_domain: DomainConfig) -> None:
    config = fixture_domain.model_copy(
        update={
            "hierarchy": [
                fixture_domain.hierarchy[0],
                fixture_domain.hierarchy[1].model_copy(
                    update={
                        "heading_pattern": r"^(?P<label>\d+\.\d+)$",
                        "title_on_next_line": True,
                        "title_in_margin": True,
                    }
                ),
            ]
        }
    )
    items = [
        Block(1, "1.1", is_note=True),
        Block(1, "Joining", is_note=True),
        Block(1, "anyone may join."),
        Block(1, "1.2", is_note=True),
        Block(1, "members pay a fee"),  # no caption: body text, not a title
    ]
    sections = extract_sections(items, config, VERSION_ID)
    assert [(s.label, s.title, s.normalised_text) for s in sections] == [
        ("1.1", "Joining", "anyone may join."),
        ("1.2", None, "members pay a fee"),
    ]
