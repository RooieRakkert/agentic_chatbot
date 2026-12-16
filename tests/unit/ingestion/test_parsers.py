import pymupdf
import pytest

from knowledge_platform.contracts import InvalidSourceError
from knowledge_platform.ingestion.parsers import parsers
from knowledge_platform.ingestion.parsers.tables import table_to_markdown

TEXT = b"""Intro line

| Size | Fee |
|------|-----|
| Small | 30 |

After the table.
"""


def test_registered_parsers() -> None:
    assert {"pdf", "text"} <= set(parsers.names())


def test_text_parser_splits_text_and_tables() -> None:
    page = parsers.create("text").parse(TEXT).pages[0]
    assert [e.kind for e in page.elements] == ["text", "table", "text"]
    assert page.elements[1].rows == [["Size", "Fee"], ["Small", "30"]]
    assert page.elements[2].text.strip() == "After the table."


def test_text_parser_rejects_binary() -> None:
    with pytest.raises(InvalidSourceError):
        parsers.create("text").parse(b"\xff\xfe\x00")


def test_markdown_table_escapes_pipes_and_pads_rows() -> None:
    assert table_to_markdown([["a|b", "c"], ["d"]]) == "| a\\|b | c |\n|---|---|\n| d |  |"


def make_pdf(*pages: str) -> bytes:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text)
    data: bytes = document.tobytes()
    return data


def test_pdf_parser_reads_pages_in_order() -> None:
    parsed = parsers.create("pdf").parse(make_pdf("Artikel 1\nEerste lid", "Second page"))
    assert [p.number for p in parsed.pages] == [1, 2]
    assert "Eerste lid" in parsed.pages[0].elements[0].text
    assert parsed.parser_name == "pdf"


@pytest.mark.parametrize("data", [b"not a pdf", b"%PDF-1.7 truncated garbage"])
def test_pdf_parser_rejects_malformed_files(data: bytes) -> None:
    with pytest.raises(InvalidSourceError):
        parsers.create("pdf").parse(data)
