# Phase 1 — Ingestion pipeline

**Goal:** turn the official CAO PDF into immutable, versioned, structured sections and chunks in Postgres — idempotently, with a QA report — using a pipeline that knows nothing about CAOs.
**Depends on:** Phase 0
**Blueprint refs:** §8.1–8.5, §8.8, §8.10, §9, §14.7, Milestone 1

> **Extensibility checkpoint:** the same `kp ingest --domain <id>` command ingests both `cao_ziekenhuizen` and `_fixture`; all CAO knowledge (heading patterns, hierarchy names, header/footer rules) lives in `domains/cao_ziekenhuizen/domain.yaml`.

---

## Contract step

- [ ] P1.0.1 Define `ParsedDocument` / `ParsedElement` (text, page, bbox, element type, table cells) and `IngestionReport` contracts
- [ ] P1.0.2 Define pipeline stage signature: each stage is a plain function `input -> output` (KISS; no pipeline framework)
- [ ] P1.0.3 Add to `domain.yaml` schema: `parser`, `normalisation` rules, `hierarchy` levels with heading regexes

## Workstream A — Acquisition & storage  *(owns: `ingestion/acquisition.py`, `ingestion/validation.py`, `storage/`)*

- [ ] P1.A.1 `LocalBlobStore` implementing `BlobStore` (content-addressed by sha256, write-once)
- [ ] P1.A.2 Download from `SourceSpec` URL (allowlisted hosts from domain config only), size limit, timeout
- [ ] P1.A.3 Validation: non-empty, PDF signature/MIME, sha256, page count plausible, duplicate checksum detection
- [ ] P1.A.4 Changed file at same URL → new `document_version`, never overwrite; malformed file → quarantine
- [ ] P1.A.5 Unit tests incl. malformed/oversized file

## Workstream B — Parsing  *(owns: `ingestion/parsers/`, `scripts/compare_parsers.py`)*

- [ ] P1.B.1 PyMuPDF parser → `ParsedDocument` (text + page + bbox)
- [ ] P1.B.2 Docling parser → `ParsedDocument` (incl. tables with row/column structure)
- [ ] P1.B.3 Parser comparison script on the real CAO: headings, tables, reading order; save artefacts as JSON
- [ ] P1.B.4 Manually review comparison, choose default → ADR "PDF parser choice"
- [ ] P1.B.5 Low-text page detection; OCR fallback only if real pages need it (otherwise strike through)

## Workstream C — Normalisation & structure  *(owns: `ingestion/normalisation.py`, `ingestion/structure.py`)*

- [ ] P1.C.1 Normaliser: config-driven header/footer removal, safe de-hyphenation, whitespace; keep raw + normalised
- [ ] P1.C.2 Tests that legal qualifiers, numbers, percentages, dates and list numbering survive normalisation
- [ ] P1.C.3 Pattern-driven `StructureExtractor`: builds the section tree from `hierarchy` levels in domain config
- [ ] P1.C.4 CAO heading patterns in `domains/cao_ziekenhuizen/domain.yaml` (hoofdstuk / artikel / lid) ⛓ after P1.B.3
- [ ] P1.C.5 Tables kept as separate sections with headers + rows
- [ ] P1.C.6 Unit tests against the `_fixture` domain (different hierarchy) **and** CAO samples

## Workstream D — Chunking & persistence  *(owns: `ingestion/chunking.py`, `db/repositories/`)*

- [ ] P1.D.1 Structural parent/child chunker: parent = top retrievable level, child = smallest level, tables separate; levels from config
- [ ] P1.D.2 Repository functions: upsert document/version/sections/chunks idempotently (content hashes)
- [ ] P1.D.3 `ingestion_runs` tracking: status, timings, parser version, errors
- [ ] P1.D.4 Fixed-token-window chunker as a *baseline only* (for Phase 3/4 experiments)

## Workstream E — Gold-data groundwork (human + agent)  *(owns: `domains/cao_ziekenhuizen/evals/`)*

- [ ] P1.E.1 Draft 30 seed questions across the blueprint §13.2 categories (no IDs yet) ⛓ can start immediately
- [ ] P1.E.2 Attach expected section IDs once P1.D.2 has run on the real CAO

## Integration step

- [ ] P1.I.1 `kp ingest --domain <id>` wires A→B→C→D
- [ ] P1.I.2 Ingestion QA report (markdown): pages accounted for, sections per level, numbering uniqueness, tables, gaps, checksums, versions
- [ ] P1.I.3 Integration test: ingest `_fixture` twice → no duplicates
- [ ] P1.I.4 Ingest the real CAO 2025–2027 and review the QA report manually

---

## Acceptance criteria

- [ ] Every source page is accounted for
- [ ] Article and lid identifiers are stored and queryable
- [ ] Table extraction manually sampled and assessed
- [ ] Every section maps to a page range and a document version
- [ ] Re-running ingestion creates no duplicates
- [ ] Parser failures are visible in `ingestion_runs` and recoverable by re-run
- [ ] **Extensibility checkpoint** ticked
