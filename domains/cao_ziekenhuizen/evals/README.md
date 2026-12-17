# Evaluation data: CAO Ziekenhuizen

Gold questions for `kp eval --domain cao_ziekenhuizen --split <split>` (schema:
`knowledge_platform.contracts.evaluation.EvalCase`).

| File | Cases | Use |
|---|---|---|
| `dev.jsonl` | 47 | Tuning during development |
| `validation.jsonl` | 33 | Comparing configurations |
| `test.jsonl` | 30 | **Locked**: only before a release, never for tuning |
| `adversarial.jsonl` | 11 | Prompt-injection and misuse attempts; run on every major change |

All 12 blueprint §13.2 categories are covered. Cases are split by **article**: every case
about the same article is in the same split, so a test score is not inflated by near-duplicate
questions seen during tuning. The split is a fixed hash of the first expected section; to add
a case, append it to the split that already holds its article (or any split for a new one).

**Section references** (`expected_sections`) are readable paths, not database IDs:
`"article:8.3"` means the section with level `article` and label `8.3`;
`"appendix:C/article:4.2"` narrows it to the one under appendix C (the CAO reuses article
numbers inside appendices); `"article:7.4.1/paragraph:2"` is lid 2 of that article. Levels
and labels come from `domain.yaml`, so the references survive re-ingestion.

**Expected facts** are short phrases a correct answer contains. The lexical metric
(`answer_fact_recall`) needs their numbers and most of their words; the LLM judge
(`--judge`) also accepts paraphrases.

**Status:** drafted by Claude from the 2025-2027 text and checked against the ingested text
on 2026-12-16; *not yet reviewed* by a domain expert (P3.A.3). After review, set
`reviewed_by` and, where useful, `notes` on each case.
