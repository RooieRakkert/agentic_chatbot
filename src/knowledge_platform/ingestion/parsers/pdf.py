"""PDF parser on PyMuPDF: text blocks in reading order, plus tables (ADR-014).

With a `PageLayout` (margin notes) the page is read line by line instead: margin notes, such
as an article's caption and number left of its text, become one line each, placed before the
body text at the same height. Table detection is off then, because the margin and body
columns look like a table grid to it."""

from dataclasses import dataclass

import pymupdf

from knowledge_platform.contracts import (
    InvalidSourceError,
    PageLayout,
    ParsedDocument,
    ParsedElement,
    ParsedPage,
)
from knowledge_platform.ingestion.parsers.tables import table_to_markdown

# Bump when this module's output changes, so unchanged sources are re-ingested.
REVISION = "2"
# A detected grid with this share of empty cells is page layout around body text, not a table.
MAX_EMPTY_CELL_RATIO = 0.45
# Spans further apart than this on one line are separate pieces (a caption and a number).
SPAN_GAP = 8.0
# A margin note may end this far right of the body column's start (numbers stick out).
MARGIN_OVERHANG = 30.0
# Lines whose tops are this close belong to the same row.
ROW_TOLERANCE = 3.0


class PdfParser:
    name = "pdf"
    version = f"pymupdf-{pymupdf.__version__}/{REVISION}"

    def parse(self, data: bytes, layout: PageLayout | None = None) -> ParsedDocument:
        if not data.startswith(b"%PDF-"):
            raise InvalidSourceError("not a PDF (missing %PDF- signature)")
        try:
            document = pymupdf.open(stream=data, filetype="pdf")
        except (RuntimeError, ValueError) as exc:  # PyMuPDF's errors subclass these
            raise InvalidSourceError(f"unreadable PDF: {exc}") from exc
        with document:
            if document.page_count == 0:
                raise InvalidSourceError("PDF has no pages")
            pages = [
                _parse_page(i + 1, document[i])
                if layout is None
                else _parse_page_with_margin(i + 1, document[i], layout.margin_notes_before_x)
                for i in range(document.page_count)
            ]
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


@dataclass
class _Piece:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


def _parse_page_with_margin(number: int, page: pymupdf.Page, body_x: float) -> ParsedPage:
    pieces = sorted(_pieces(page), key=lambda p: (p.y0, p.x0))
    notes: list[list[_Piece]] = []
    body: list[_Piece] = []
    for piece in pieces:
        if not (piece.x0 < body_x and piece.x1 <= body_x + MARGIN_OVERHANG):
            body.append(piece)
            continue
        # A wrapped note continues just below, in the same horizontal band.
        for note in notes:
            last = note[-1]
            below = 0 < piece.y0 - last.y0 < 1.6 * (last.y1 - last.y0)
            if below and piece.x0 < last.x1 and last.x0 < piece.x1:
                note.append(piece)
                break
        else:
            notes.append([piece])

    # A note beside a note nearer the body (a caption beside its article number) is read
    # right after that one, even when it starts a line higher.
    anchors = [n[0].y0 for n in notes]
    for i, note in enumerate(notes):
        top, bottom = note[0].y0, note[-1].y1
        beside = [
            j
            for j, other in enumerate(notes)
            if other[0].x0 > note[0].x1 and other[0].y0 < bottom and top < other[-1].y1
        ]
        if beside:
            anchors[i] = notes[min(beside, key=lambda j: notes[j][0].y0)][0].y0

    # (row top, 0 = margin / 1 = body, -x0, text): in a row, the note nearest the body first.
    items = [(anchors[i], 0, -n[0].x0, " ".join(p.text for p in n)) for i, n in enumerate(notes)]
    items += [(p.y0, 1, 0.0, p.text) for p in body]
    items.sort(key=lambda item: item[0])
    rows: list[list[tuple[float, int, float, str]]] = []
    for item in items:
        if rows and item[0] - rows[-1][0][0] <= ROW_TOLERANCE:
            rows[-1].append(item)
        else:
            rows.append([item])
    elements: list[ParsedElement] = []
    lines: list[str] = []  # consecutive body lines form one element (for de-hyphenation)
    for row in rows:
        for _, column, _, text in sorted(row, key=lambda item: (item[1], item[2])):
            if column == 1:
                lines.append(text)
                continue
            if lines:
                elements.append(ParsedElement(kind="text", text="\n".join(lines)))
                lines = []
            elements.append(ParsedElement(kind="note", text=text))
    if lines:
        elements.append(ParsedElement(kind="text", text="\n".join(lines)))
    return ParsedPage(number=number, elements=elements)


def _pieces(page: pymupdf.Page) -> list[_Piece]:
    """Text lines, split where characters are far apart (a caption and a number set on one
    line)."""
    pieces: list[_Piece] = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            current: _Piece | None = None
            for span in line["spans"]:
                for char in span["chars"]:
                    x0, y0, x1, y1 = char["bbox"]
                    if char["c"].isspace():
                        if current is not None:
                            current.text += " "
                        continue
                    if current is not None and x0 - current.x1 <= SPAN_GAP:
                        current.x1, current.y1 = x1, max(current.y1, y1)
                        current.text += char["c"]
                        continue
                    if current is not None:
                        pieces.append(current)
                    current = _Piece(x0, y0, x1, y1, char["c"])
            if current is not None:
                pieces.append(current)
    for piece in pieces:
        piece.text = " ".join(piece.text.split())
    return pieces


def _is_data_table(rows: list[list[str | None]]) -> bool:
    """One row or one column, or mostly empty cells: layout, not data. Keep it as text."""
    cells = [cell for row in rows for cell in row]
    if len(rows) < 2 or max(len(row) for row in rows) < 2:
        return False
    empty = sum(1 for cell in cells if not (cell or "").strip())
    return empty / len(cells) < MAX_EMPTY_CELL_RATIO


def _cell(value: str | None) -> str:
    return " ".join((value or "").split())
