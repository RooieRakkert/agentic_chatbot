# Phase 1 — Ingestion pipeline

**Goal:** turn the official CAO PDF into immutable, versioned, structured sections and chunks in Postgres — idempotently, with a QA report — using a pipeline that knows nothing about CAOs.
**Depends on:** Phase 0
**Blueprint refs:** §8.1–8.5, §8.8, §8.10, §9, §14.7, Milestone 1

> **Extensibility checkpoint:** the same `kp ingest --domain <id>` command ingests both `cao_ziekenhuizen` and `_fixture`; all CAO knowledge (heading patterns, hierarchy names, header/footer rules) lives in `domains/cao_ziekenhuizen/domain.yaml`.
> - [x] Ticked: both packs ingest through the same command; the R1 guard test passes (it caught and removed CAO words from comments during the build).

---

## Contract step

- [x] P1.0.1 Define `ParsedDocument` / `ParsedElement` (text, page, bbox, element type, table cells) and `IngestionReport` contracts — *no bbox: nothing needs it yet (YAGNI)*
- [x] P1.0.2 Define pipeline stage signature: each stage is a plain function `input -> output` (KISS; no pipeline framework)
- [x] P1.0.3 Add to `domain.yaml` schema: `parser`, `normalisation` rules, `hierarchy` levels with heading regexes — *plus `skip_pages`, `download_url`, `sha256`, `title_on_next_line`, `depth`, `chunking`*

## Workstream A — Acquisition & storage  *(owns: `ingestion/acquisition.py`, `ingestion/validation.py`, `storage/`)*

- [x] P1.A.1 `LocalBlobStore` implementing `BlobStore` (content-addressed by sha256, write-once)
- [x] P1.A.2 Download from `SourceSpec` URL (allowlisted hosts from domain config only), size limit, timeout — *allowlist = the host of the source's canonical `url`; HTTPS only*
- [x] P1.A.3 Validation: non-empty, PDF signature/MIME, sha256, page count plausible, duplicate checksum detection — *signature check lives in the parser; duplicates are refused by the unique `sha256` column*
- [x] P1.A.4 Changed file at same URL → new `document_version`, never overwrite; malformed file → quarantine — *a changed file is quarantined and the run fails with "add it as a new source entry": versions are declared by the curator, never created silently*
- [x] P1.A.5 Unit tests incl. malformed/oversized file

## Workstream B — Parsing  *(owns: `ingestion/parsers/`, `scripts/compare_parsers.py`)*

- [x] P1.B.1 PyMuPDF parser → `ParsedDocument` (text + page + bbox)
- [x] ~~P1.B.2 Docling parser → `ParsedDocument` (incl. tables with row/column structure)~~ not needed: PyMuPDF recovers all headings and the sampled tables (ADR-014); revisit for salary tables in Phase 7
- [x] ~~P1.B.3 Parser comparison script on the real CAO~~ not needed without a second parser; the QA report plays this role
- [x] P1.B.4 Manually review comparison, choose default → ADR "PDF parser choice" — *[ADR-014](../docs/adr/014-pdf-parser.md)*
- [x] ~~P1.B.5 Low-text page detection; OCR fallback only if real pages need it~~ detection done (QA report); OCR not needed: no low-text pages in the CAO

## Workstream C — Normalisation & structure  *(owns: `ingestion/normalisation.py`, `ingestion/structure.py`)*

- [x] P1.C.1 Normaliser: config-driven header/footer removal, safe de-hyphenation, whitespace; keep raw + normalised
- [x] P1.C.2 Tests that legal qualifiers, numbers, percentages, dates and list numbering survive normalisation
- [x] P1.C.3 Pattern-driven `StructureExtractor`: builds the section tree from `hierarchy` levels in domain config — *a function, not a Protocol: one implementation (YAGNI)*
- [x] P1.C.4 CAO heading patterns in `domains/cao_ziekenhuizen/domain.yaml` (hoofdstuk / artikel / lid) — *plus paragraaf (3.1) and bijlage*
- [x] P1.C.5 Tables kept as separate sections with headers + rows (Markdown)
- [x] P1.C.6 Unit tests against the `_fixture` domain (different hierarchy) **and** CAO samples

## Workstream D — Chunking & persistence  *(owns: `ingestion/chunking.py`, `db/repositories/`)*

- [x] P1.D.1 Structural parent/child chunker: parent = top retrievable level, child = smallest level, tables separate; levels from config
- [x] P1.D.2 Repository functions: upsert document/version/sections/chunks idempotently — *deterministic UUIDv5 IDs; a version's content is replaced as a whole*
- [x] P1.D.3 `ingestion_runs` tracking: status, timings, parser version, errors — *stats column holds the QA report*
- [x] P1.D.4 Fixed-token-window chunker as a *baseline only* (`chunking.window_chunks`)

## Workstream E — Gold-data groundwork (human + agent)  *(owns: `domains/cao_ziekenhuizen/evals/`)*

- [x] P1.E.1 Draft 30 seed questions across the blueprint §13.2 categories — *since split into the [gold dataset](../domains/cao_ziekenhuizen/evals/README.md) (P3.A.4); expert review is P3.A.3*
- [x] P1.E.2 Attach expected section IDs once P1.D.2 has run on the real CAO — *as readable refs (`article:8.3`), see the evals README*

## Integration step

- [x] P1.I.1 `kp ingest --domain <id>` wires A→B→C→D
- [x] P1.I.2 Ingestion QA report (markdown): pages accounted for, sections per level, numbering uniqueness, tables, gaps, checksums, versions
- [x] P1.I.3 Integration test: ingest `_fixture` twice → no duplicates
- [x] P1.I.4 Ingest the real CAO 2025–2027 and review the QA report manually

---

## Acceptance criteria

- [x] Every source page is accounted for — *146 = 118 covered + 15 skipped by config + 13 blank separator pages*
- [x] Article and lid identifiers are stored and queryable — *206 articles, 739 leden; `level` + `label` indexed*
- [x] Table extraction manually sampled and assessed — *ADR-014: data tables good; salary scales (Bijlage M) need curation in Phase 7*
- [x] Every section maps to a page range and a document version
- [x] Re-running ingestion creates no duplicates — *integration test, and verified on the CAO*
- [x] Parser failures are visible in `ingestion_runs` and recoverable by re-run — *integration test*
- [x] **Extensibility checkpoint** ticked

---

## Notes from the build (2026-12-16)

- **Real CAO result:** 1035 sections (16 chapters, 12 appendices, 21 paragraafs, 206 articles,
  739 leden, 40 tables) and 1074 chunks (869 child, 205 parent). About 30 s per ingest.
- **Known structure noise** (all in the QA report): numbered lists inside Begripsbepalingen,
  the preamble and Bijlage E look like leden; footnote digits stick to some titles; the salary
  tables after artikel 7.6.2 nest under that article (there is no numbered heading for them).
- **For Phase 2:** retrieval searches `role = 'child'` chunks and expands to `parent_chunk_id`.
  Section IDs are `uuid5(version_id, path)`, so references survive re-ingestion.
