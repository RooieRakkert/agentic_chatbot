# ADR-014: PyMuPDF as the default PDF parser

**Status:** Accepted (Phase 1)

## Context
The CAO PDF (146 pages, publication 2025-002) is born-digital: every page has a text layer,
headings sit on their own lines, and tables are drawn with ruling lines. We need text in
reading order with page numbers, plus tables with rows and columns.

The plan proposed comparing PyMuPDF with Docling. Docling pulls in PyTorch and layout models
(several GB) and is slower; it shines on scanned or complex multi-column layouts.

## Decision
Use **PyMuPDF** (`pymupdf`, registered as parser `pdf`):
- `page.get_text("blocks")` for text in reading order;
- `page.find_tables()` for tables, rendered as Markdown sections; detected grids with one
  row/column or >= 45% empty cells are page layout around body text, not data, and stay text.

Docling was **not** installed for a side-by-side comparison (P1.B.2/B.3 struck through):
PyMuPDF already recovers every heading level we need (206 articles, 739 paragraphs, with
13 blank separator pages the only pages without content) and all 40 data tables we sampled
have correct rows and columns. The parser sits behind `DocumentParser`, so Docling can be
added as a second plugin (`parser: docling`) without touching the pipeline.

## Consequences
- Fast (about 30 s for the whole CAO, mostly table detection), no GPU or model downloads.
- Known weak spots, all listed in the ingestion QA report:
  - Salary scale pages (Bijlage M, pp. 134-141) use a font whose digits partly extract as
    control characters, and their grid layout splits into several small tables. Phase 7
    (structured data) must curate these tables from a validated source instead of trusting
    the extraction; that is the moment to try Docling or manual curation.
  - Footnote markers are glued to the preceding word (e.g. a title ending in `...commissie3`).
  - Numbered lists inside a paragraph look like new paragraphs (e.g. artikel 8.4), which the
    QA report flags as duplicate labels.
- No OCR: the QA report lists pages with almost no extractable text; there are none, so OCR
  (P1.B.5) is not needed for this source.
