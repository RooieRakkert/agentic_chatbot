from knowledge_platform.contracts import DomainConfig, ParsedDocument, ParsedElement, ParsedPage
from knowledge_platform.ingestion.chunking import chunk_sections
from knowledge_platform.ingestion.normalisation import Block
from knowledge_platform.ingestion.report import _ranges, build_report, render_markdown
from knowledge_platform.ingestion.structure import extract_sections
from tests.unit.ingestion.conftest import VERSION_ID


def test_report_accounts_for_pages_and_flags_numbering(fixture_domain: DomainConfig) -> None:
    source = fixture_domain.sources[0].model_copy(update={"skip_pages": []})
    texts = ["PART I - A\nRule A1. x\nRule A3. y\nRule A3. z", "", "header only"]
    parsed = ParsedDocument(
        pages=[
            ParsedPage(number=i, elements=[ParsedElement(kind="text", text=t)])
            for i, t in enumerate(texts, start=1)
        ],
        parser_name="text",
        parser_version="1",
    )
    blocks = [Block(1, line) for line in texts[0].splitlines()]  # page 3 lost its header
    sections = extract_sections(blocks, fixture_domain, VERSION_ID)
    report = build_report(
        config=fixture_domain,
        source=source,
        sha256="0" * 64,
        parsed=parsed,
        blocks=blocks,
        sections=sections,
        chunks=chunk_sections(sections, fixture_domain),
    )
    assert report.empty_pages == [2, 3]
    assert report.low_text_pages == [2, 3]
    assert report.sections_per_level == {"part": 1, "rule": 3}
    assert report.duplicate_labels == ["Part I A: Rule A3 (2x)"]
    assert report.numbering_gaps == ["Part I A \u203a Rule A3 y: follows 1"]
    assert "Empty after cleanup (blank, or only running headers): 2-3" in render_markdown(report)


def test_page_ranges() -> None:
    assert _ranges([1, 2, 3, 7, 9, 10]) == "1-3, 7, 9-10"
    assert _ranges([]) == "none"
