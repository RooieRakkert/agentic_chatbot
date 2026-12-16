"""PDF parser on PyMuPDF: text blocks in reading order, plus tables (ADR-014)."""

import pymupdf

from knowledge_platform.contracts import (
    InvalidSourceError,
    ParsedDocument,
    ParsedElement,
    ParsedPage,
)
from knowledge_platform.ingestion.parsers.tables import table_to_markdown

# Bump when this module's output changes, so unchanged sources are re-ingested.
REVISION = "1"
# A detected grid with this share of empty cells is page layout around body text, not a table.
MAX_EMPTY_CELL_RATIO = 0.45


class PdfParser:
    name = "pdf"
    version = f"pymupdf-{pymupdf.__version__}/{REVISION}"

    def parse(self, data: bytes) -> ParsedDocument:
        if not data.startswith(b"%PDF-"):
            raise InvalidSourceError("not a PDF (missing %PDF- signature)")
        try:
            document = pymupdf.open(stream=data, filetype="pdf")
        except (RuntimeError, ValueError) as exc:  # PyMuPDF's errors subclass these
            raise InvalidSourceError(f"unreadable PDF: {exc}") from exc
        with document:
            if document.page_count == 0:
                raise InvalidSourceError("PDF has no pages")
            pages = [_parse_page(i + 1, document[i]) for i in range(document.page_count)]
        return ParsedDocument(pages=pages, parser_name=self.name, parser_version=self.version)


def _parse_page(number: int, page: pymupdf.Page) -> ParsedPage:
    tables = [t for t in page.find_tables().tables if _is_data_table(t.extract())]
    table_rects = [pymupdf.Rect(t.bbox) for t in tables]

    positioned: list[tuple[float, ParsedElement]] = []
    for x0, y0, x1, y1, text, _block_no, block_type in page.get_text("blocks"):
        centre = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if block_type != 0 or any(centre in rect for rect in table_rects):
            continue  # images, and text that is part of a table
        positioned.append((y0, ParsedElement(kind="text", text=text)))

    for table, rect in zip(tables, table_rects, strict=True):
        rows = [[_cell(cell) for cell in row] for row in table.extract()]
        element = ParsedElement(kind="table", text=table_to_markdown(rows), rows=rows)
        # Insert before the first text block that starts below the table's top edge.
        index = next((i for i, (y, _) in enumerate(positioned) if y >= rect.y0), len(positioned))
        positioned.insert(index, (rect.y0, element))

    return ParsedPage(number=number, elements=[element for _, element in positioned])


def _is_data_table(rows: list[list[str | None]]) -> bool:
    """One row or one column, or mostly empty cells: layout, not data. Keep it as text."""
    cells = [cell for row in rows for cell in row]
    if len(rows) < 2 or max(len(row) for row in rows) < 2:
        return False
    empty = sum(1 for cell in cells if not (cell or "").strip())
    return empty / len(cells) < MAX_EMPTY_CELL_RATIO


def _cell(value: str | None) -> str:
    return " ".join((value or "").split())
