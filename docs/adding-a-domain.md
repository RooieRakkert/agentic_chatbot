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
| `sources` | Manifest: one entry per document **version** (`id`, `document`, `title`, `url`, `version_label`, `valid_from`, optional `valid_until` (inclusive) and `path` for a file shipped in the pack, `licence_note`). Entries with the same `document` are versions of one document |
| `hierarchy` | Structure levels, outermost first. Each has `name`, `display_name` and a `heading_pattern` regex with a named group `label` (and optional `title`) |
| `parser` | Name of a registered document parser plugin (from Phase 1) |
| `enabled_tools` | Agent tools this domain may use (from Phase 5) |

## 3. Validate
```bash
uv run kp domains validate <domain_id>
```
Errors name the file, the field and the problem, e.g.
`sources.0.valid_from: Input should be a valid date`.

## Later steps (added by their phase)
- Phase 1: `ingest --domain <id>` and the ingestion QA report.
- Phase 2: prompt fragments in `prompts/`.
- Phase 3: gold dataset in `evals/` and running evaluations.
- Phase 4: `vocabulary.yaml` (synonyms, abbreviations).

## If the domain needs something new
Don't add `if domain == ...` to core code. Build a generic plugin, register it by name, and
select it in `domain.yaml` (see [ADR-011](adr/011-domain-packs.md)).
