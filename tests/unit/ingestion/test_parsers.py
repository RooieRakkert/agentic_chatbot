import pymupdf
import pytest

from knowledge_platform.contracts import InvalidSourceError, PageLayout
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


def margin_page() -> bytes:
    """A code-of-conduct style page: caption (two lines) and number in the margin, body right.
    The caption starts a line above the number, as in real documents."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((70, 100), "Heading of the chapter, running into the body column")
    page.insert_text((70, 130), "Gifts of")
    page.insert_text((70, 144), "little value")
    page.insert_text((180, 144), "6.2.2")
    page.insert_text((240, 144), "Gifts are allowed up to a value-")
    page.insert_text((240, 158), "limit of 50 per time.")
    page.insert_text((110, 190), "Explanation")
    page.insert_text((240, 190), "The limit follows public rules.")
    page.insert_text((70, 230), "Caption" + " " * 20 + "5.4.2")  # caption and number, one line
    page.insert_text((240, 230), "Reminder text.")
    data: bytes = document.tobytes()
    return data


def test_pdf_margin_notes_come_before_the_body_text() -> None:
    layout = PageLayout(margin_notes_before_x=205)
    elements = parsers.create("pdf").parse(margin_page(), layout).pages[0].elements
    assert [(e.kind, e.text) for e in elements] == [
        ("text", "Heading of the chapter, running into the body column"),
        ("note", "6.2.2"),
        ("note", "Gifts of little value"),
        ("text", "Gifts are allowed up to a value-\nlimit of 50 per time."),
        ("note", "Explanation"),
        ("text", "The limit follows public rules."),
        ("note", "5.4.2"),
        ("note", "Caption"),
        ("text", "Reminder text."),
    ]


def test_pdf_without_layout_keeps_plain_reading() -> None:
    elements = parsers.create("pdf").parse(margin_page()).pages[0].elements
    assert all(e.kind == "text" for e in elements)
