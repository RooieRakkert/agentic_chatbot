# ADR-003: Structural chunking; search small, show the whole section

**Status:** Accepted (Phase 4)

## Context
Chunks are the unit of search and of evidence. Small chunks (one CAO *lid*) rank precisely
and cite precisely, but an answer often needs the rest of the article: conditions, exceptions,
the table it refers to. Large chunks give the LLM context but blur the ranking.

## Decision
- **Chunks follow the document structure**, never fixed-size windows: a domain names its
  `child_level` (the searched unit; for the CAO the paragraph, *lid*) and `parent_level`
  (the context unit; the article). Long sections are split at `max_child_tokens` (400, under
  the e5 limit of 512) on paragraph boundaries. Fixed windows were not tried: they cut through
  articles and paragraphs and would make citations to an article and lid impossible.
- **Parent context** (`retrieval.parent_context`, on for the CAO): search the small chunks,
  then hand the LLM each hit's parent section; hits in the same article merge into one passage.
  The evidence score (similarity of the matched paragraph) and rank are kept.

## Measurements (2026-12-17, hybrid retrieval, Gemma 4 12B, judge `judge_v1`)

| | dev: facts (judge) | dev: unsupported | val: facts (judge) | val: unsupported | val: behaviour | answer p50 |
|---|---|---|---|---|---|---|
| paragraph chunks | 0.939 | 0.096 | 0.891 | 0.087 | 0.839 | 3.7 s |
| **paragraph chunks + parent context** | **0.975** | **0.063** | **0.909** | **0.057** | 0.806 | 5.1 s |
| article chunks (re-ingested in a separate database) | 0.990 | 0.060 | 0.942 | 0.061 | 0.839 | 4.4 s |

Retrieval with article chunks (hybrid): dev hit@8 1.000, MRR 0.838; validation 0.893 / 0.730,
against 0.970 / 0.840 and 0.893 / 0.766 for paragraph chunks.

## Consequences
- More context clearly helps the answers: the judge finds more expected facts and fewer
  unsupported claims with either form of article context.
- Article chunks and parent context are within the noise of 31 to 40 questions of each other.
  Parent context was chosen because it needs no re-ingestion, keeps paragraph-precise search
  and evaluation, and works for any domain that names a `parent_level`.
- Citations now point to the article, not the lid; the answer text can still name the lid.
- Answers take about 1.4 s longer (more prompt tokens), and a long article uses more of the
  6,000-token evidence budget, so fewer distinct articles fit.
