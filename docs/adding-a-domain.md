# Adding a knowledge domain

> First draft (Phase 0). Each phase extends this guide with its step. The acceptance test:
> a new domain needs **no changes under `src/`**.

## 1. Create the pack
```text
domains/<domain_id>/
├── domain.yaml   # required
└── README.md     # curator notes: sources, licensing, quirks
```
`<domain_id>` is lowercase letters, digits and underscores, and must equal `id` in the YAML.
Use [`domains/_fixture/domain.yaml`](../domains/_fixture/domain.yaml) as a small template.

## 2. Fill in `domain.yaml`
The schema is `knowledge_platform.contracts.DomainConfig`. Unknown keys are errors.

| Key | Meaning |
|---|---|
| `id`, `name`, `language`, `description` | Identity. `language` is an ISO 639-1 code |
| `scope`, `out_of_scope` | What the assistant may and may not answer; used in prompts and abstention |
| `disclaimer` | Shown with answers |
| `sources` | Manifest: one entry per document **version** (`id`, `document`, `title`, `url`, `version_label`, `valid_from`, optional `valid_until` (inclusive), `licence_note`). Give either `path` (file shipped in the pack) or `download_url` (same host as `url`). Pin `sha256` once you have checked the file: a changed file is then quarantined instead of ingested. `skip_pages` (e.g. `["1-9"]`) leaves out cover and table of contents. Entries with the same `document` are versions of one document. One file may serve several sources (e.g. a code and its regulations in one PDF, split with `skip_pages`). `layout: {margin_notes_before_x: <x>}` for PDFs with captions and article numbers in the left margin (ADR-017). `heading_patterns` replaces or (with `null`) switches off levels' heading patterns for a file with its own numbering scheme |
| `test_only` | Optional, default `false`. `true` for packs used only by automated tests (like `_fixture`): the API and chat do not offer them |
| `hierarchy` | Structure levels, outermost first. Each has `name`, `display_name` and a `heading_pattern` regex with a named group `label` (and optional `title`). `title_on_next_line: true` when titles are printed under the heading; `depth` when two levels are siblings (e.g. chapters and appendices both at depth 0). `title_in_margin: true` when, in a margin layout, the title is the caption beside the number (a heading without a caption then has no title, instead of swallowing the first sentence). `preamble` and `table` are reserved names |
| `parser` | Registered document parser: `pdf` (PyMuPDF) or `text` (UTF-8, Markdown tables) |
| `normalisation.drop_line_patterns` | Regexes for running headers/footers to remove |
| `chunking` | `parent_level` (whole sections used as expansion context), `child_level` (retrieval unit, default the deepest level), token budgets |
| `preamble_display_name`, `table_display_name` | How the core's own section types are named in citations |
| `references` | How users cite a section, e.g. `level: article`, `pattern: '(?i)\bart(?:ikel)?\s*(?P<label>\d+(?:\.\d+)+)'`. A match fetches that section directly, ahead of the search results |
| `retrieval` | Overrides of the retrieval defaults ([`RetrievalConfig`](../src/knowledge_platform/contracts/retrieval.py)), at least `text_search_config`: the Postgres language for word stemming, e.g. `dutch`, `english` |
| `abstention_message` | What the assistant says, in the domain's language, when the sources do not answer the question |
| `intents` | What the agent recognises: `question`, `section_lookup`, `comparison`, `handoff`, `out_of_scope` (default: `question`, `out_of_scope`) |
| `enabled_tools` | Agent tools this domain may use: `search_knowledge`, `get_section`, `compare_sections`, `get_applicable_version`, `request_human_review`. Each intent needs its tools (validation says which); without `get_applicable_version` the agent skips version resolution ([ADR-005](adr/005-agent-orchestration.md)) |
| `handoff_message` | What the assistant says, in the domain's language, after handing a question to a person |

## 3. Validate
```bash
uv run kp domains validate <domain_id>
```
Errors name the file, the field and the problem, e.g.
`sources.0.valid_from: Input should be a valid date`.

## 4. Ingest and review the QA report
```bash
docker compose up -d --wait && uv run alembic upgrade head
uv run kp ingest --domain <domain_id>
```
Open `data/reports/<domain_id>/<source_id>.md`. Every page must be either skipped by config,
empty after cleanup, or covered by sections. Duplicate labels and numbering gaps usually
mean a heading pattern is too loose (a numbered list looks like a heading) or too strict (a
heading is missed). Tune `domain.yaml` and re-run with `--force` until the report looks right.
Re-running is always safe: section and chunk IDs are deterministic.

## 5. Embed and chat
```bash
uv run kp embed --domain <domain_id>     # vectors for the searchable chunks
```
Optionally add `prompts/persona.md`: a few lines on who the assistant is talking to and the
words they use. It is inserted into the generic answer prompt, next to `scope`, `out_of_scope`
and `language` from `domain.yaml`. Then pick the domain in the chat UI.

## 6. Gold dataset and evaluation
Write questions with their expected sections, facts and behaviour in
`evals/dev.jsonl`, `evals/validation.jsonl` and `evals/test.jsonl` (plus `adversarial.jsonl`),
one JSON object per line; see [`domains/cao_ziekenhuizen/evals/README.md`](../domains/cao_ziekenhuizen/evals/README.md)
for the format and how to split by article. Then:
```bash
uv run kp eval --domain <domain_id> --split dev                    # retrieval only, fast
uv run kp eval --domain <domain_id> --split dev --mode full --judge  # answers too
uv run kp eval-compare data/evals/<id>/<run1>.json data/evals/<id>/<run2>.json
```
Reports land in `data/evals/<domain_id>/` ([ADR-015](adr/015-evaluation-results-as-files.md)).

## 7. Vocabulary (optional, recommended)
Users ask in everyday words; documents use formal terms. `vocabulary.yaml` next to
`domain.yaml` lists groups of interchangeable terms, and a question containing one also
searches for the others (lexical search only; the question's own words always count):
```yaml
synonyms:
  - [bijbaan, tweede baan, nevenfunctie, nevenwerkzaamheden]
  - [ORT, onregelmatigheidstoeslag]
```
Terms match as whole words. Measure each change with `kp eval`
([ADR-004](adr/004-hybrid-retrieval.md)); `configs/experiments/` has ready-made settings for
comparing vector, lexical, hybrid and reranked retrieval.

## Later steps (added by their phase)

## If the domain needs something new
Don't add `if domain == ...` to core code. Build a generic plugin, register it by name, and
select it in `domain.yaml` (see [ADR-011](adr/011-domain-packs.md)).
