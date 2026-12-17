# Domain pack: CAO Ziekenhuizen

First real domain of the platform. Everything specific to this CAO lives in this folder;
nothing under `src/` may refer to it (PLAN rule R1).

| File | Status |
|---|---|
| `domain.yaml` | v1 (Phase 0): identity, scope, disclaimer, source manifest, hierarchy |
| `vocabulary.yaml` | Phase 1/4: synonyms and abbreviations (e.g. ORT, PLB, IKB) |
| `prompts/` | Phase 2: persona and disclaimer fragments |
| `evals/` | Phase 3: gold dataset (`dev.jsonl`, `validation.jsonl`, `test.jsonl`) |

## Curator notes

- **Source:** NVZ, <https://cao-ziekenhuizen.nl/downloads>. Term 1 Feb 2025 to 31 Jan 2027
  (inclusive). Before each corpus refresh, follow the checklist in blueprint §2.3.
- **Pin the PDF in Phase 1:** record the exact download URL, retrieval date and SHA-256.
  Unions publish copies too (e.g. FNV), but the NVZ file is the canonical source.
- **Licensing:** the PDF is public but not licensed for redistribution. It is never committed
  (`.gitignore` excludes `*.pdf` and `data/`). Keep attribution in every citation.
- **Not part of this pack:** CAO UMC, AMS and other agreements. They would be separate
  domain packs with their own scope rules, never mixed in here.
- **Older versions** (2023-2025 and earlier) are added in Phase 8 as extra `sources` entries
  with the same `document: cao_ziekenhuizen` key and their own validity periods.

## Tables and calculators (Phase 7)

`structured/inpassingstabel.yaml` holds the four inpassingstabellen of Bijlage M (ip-nr 1-100,
monthly salary at 36 hours, valid 1-2-2025, 1-8-2025, 1-2-2026 and 1-8-2026), extracted with
`kp structured extract` and checked cell by cell against the PDF text.
`structured/salarisparameters.yaml` holds two values copied by hand: the 8.33% year-end bonus
(art. 7.4.1) and the 36-hour basis of the salary tables (p. 59; the ingested text places that
note under art. 7.6.2 lid 2, so the source points there).

Both are **drafts**: a reviewer checks them and sets `review_status: approved` and
`reviewed_by`. The calculators `maandsalaris` and `eindejaarsuitkering` in `domain.yaml`
work once they are approved. `maandsalaris` assumes pro rata for hours other than 36 (the CAO
names the factor 38/36 for 38 hours) and is limited to 1-38 hours.
