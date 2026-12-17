# ADR-017: Second domain, and what it changed in the core

**Status:** Accepted (2026-12-17)

## Context
The Gedragscode Geneesmiddelenreclame (CGR) is the second real domain, chosen by the project
owner. It differs from the CAO in every way that matters to ingestion: article captions and
numbers stand in the left margin beside the text, articles are numbered on two to four levels,
each rule has a separate explanation ("Toelichting"), and the same PDF also holds a second
document (the Reglement Naleving) with its own numbering. Adding it was the test of rule R1
(no domain words in `src/`).

## Audit result
Retrieval, generation, the agent, the API, the UI and evaluation needed no change. Four things
in the core were tied to the first domain's shape:

1. **PDF reading.** The parser read text blocks and detected tables; a margin layout looked
   like a table to it. Added `SourceSpec.layout.margin_notes_before_x`: lines left of that x
   that do not run into the body are margin notes, read as one line each, before the body text
   at the same height (the note nearest the body first); table detection is off in that mode.
   Margin notes are marked (`ParsedElement.kind = "note"`, `Block.is_note`).
2. **One heading scheme per domain.** Added `SourceSpec.heading_patterns` to replace or switch
   off levels' patterns per file, so a file with another numbering can share the domain's
   levels (and so its chunking, citations and references).
3. **Titles.** `title_on_next_line` took the next line even when an article had no caption,
   swallowing its first sentence. Added `HierarchyLevel.title_in_margin`: with margin notes, the
   title is the note beside the heading or nothing.
4. **Global checksum uniqueness.** `document_versions.sha256` was unique across the whole
   database, so one file could not hold two documents and two domains could not share a file.
   Now unique per document (migration 0005).

Also: the core prompts carried HR examples ("which kind of leave", "36 uur"); they are now
neutral (`answer_v2`, `understand_v2`). The parser version stored with a document version now
includes the source's reading hints, so changing them re-ingests.

## Consequences
- A domain whose PDFs use margin captions needs one number in `domain.yaml`, found by looking
  at the x positions once (documented in `adding-a-domain.md`).
- Existing CAO versions re-ingest once (parser revision 2); their section ids do not change.
- Real tables inside a margin-layout PDF are read as text. None matter in the CGR code; a
  domain that needs both would need table detection limited to the body column.
