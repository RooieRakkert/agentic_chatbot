# Evaluation data: CAO Ziekenhuizen

`seed.jsonl` holds 30 seed questions (Phase 1, task P1.E), two or three per blueprint §13.2
category. Phase 3 grows this into the reviewed gold set with dev/validation/test splits.

**Section references** (`expected_sections`) are readable paths, not database IDs:
`"article:8.3"` means the section with level `article` and label `8.3`;
`"appendix:C/article:4.2"` narrows it to the one under appendix C (the CAO reuses article
numbers inside appendices); `"article:7.4.1/paragraph:2"` is lid 2 of that article. Levels
and labels come from `domain.yaml`, so the references survive re-ingestion.

**Status:** drafted by Claude from the 2025-2027 text, *not yet reviewed* by a domain
expert (P3.A.3). Facts were checked against the ingested text on 2026-12-16.
