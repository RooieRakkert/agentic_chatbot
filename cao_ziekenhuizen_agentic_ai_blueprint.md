# Enterprise Agentic Knowledge Assistant — CAO Ziekenhuizen

**Project blueprint**  
**Document status:** Implementation blueprint / living design document  
**Prepared:** 14 December 2026  
**Initial domain:** Dutch hospital collective labour agreement (CAO Ziekenhuizen)  
**Primary language:** Dutch (with an English-capable technical foundation)  
**Deployment target:** Docker Compose on a single secured host for the initial production-style deployment  

---

## 1. Executive summary

Build a production-oriented AI knowledge assistant that answers questions about the **CAO Ziekenhuizen** for both employees and HR professionals. The system must retrieve the correct provisions, distinguish the applicable agreement version and effective date, provide verifiable citations to the original document, and abstain or ask clarifying questions when the available evidence is insufficient.

This is not intended to be a thin chatbot wrapped around a vector database. It is an end-to-end **agentic knowledge platform** comprising:

1. A reproducible document-ingestion and enrichment pipeline.
2. A versioned document repository and structured knowledge model.
3. Hybrid retrieval combining semantic, lexical and metadata search.
4. Reranking and context assembly.
5. A controlled agent workflow with explicitly permitted tools.
6. Structured-data access and deterministic calculations, with a restricted Text2SQL capability as a later milestone.
7. A comprehensive evaluation and experimentation framework.
8. Security controls, guardrails, observability and operational monitoring.
9. Automated testing, CI/CD, containerisation, backups and recovery procedures.

The first release focuses on **one agreement: CAO Ziekenhuizen 2025–2027**. The official NVZ CAO website also lists older versions, which can later support historical questions and temporal regression tests. Other agreements, including CAO UMC and Arbeidsvoorwaarden Medisch Specialisten (AMS), are deliberately excluded from the MVP. They must not be mixed into the initial corpus without explicit scope and applicability rules.

### 1.1 Product proposition

An employee should be able to ask a natural-language question such as:

> “Hoe wordt overwerk gecompenseerd als ik op een feestdag heb gewerkt?”

The assistant should:

- Identify the missing context, if any (for example, date, work pattern or relevant category).
- Determine which version of the CAO applies to the question date.
- Retrieve the exact relevant article(s), paragraphs and tables.
- Distinguish the rule from exceptions, conditions and cross-references.
- Explain the answer in accessible Dutch.
- Cite the source agreement, article, paragraph and page/section where available.
- Make it possible to open the original source.
- State uncertainty and ask a clarification or recommend HR review when needed.

An HR user should additionally be able to compare provisions, inspect evidence, retrieve full articles, and later query validated structured employment-condition data.

### 1.2 Design principles

- **Evidence before generation:** retrieval supplies evidence; the LLM must not invent provisions or citations.
- **Correct version before answer:** agreement applicability and effective dates are first-class retrieval filters.
- **One source of truth:** preserve the original document and trace every extracted chunk to it.
- **Deterministic where possible:** calculations, date logic, permissions and SQL validation must be implemented outside free-form LLM reasoning.
- **Agentic but controlled:** use an explicit state graph and allowlisted tools, not an unrestricted autonomous agent.
- **Measurable quality:** every important change is evaluated against a versioned gold dataset.
- **Secure by design:** public source documents do not make user data, conversations, infrastructure or internal HR information public.
- **Incremental complexity:** start with a modular monolith and a small set of services; introduce Spark, additional databases or Kubernetes only when there is a measured need or a deliberate learning objective.
- **Reusable foundations:** keep document ingestion and retrieval domain-configurable so another corpus could be added later without rebuilding the platform.

---

## 2. Scope and boundaries

### 2.1 MVP scope

| Area | In scope for MVP |
|---|---|
| Corpus | Official CAO Ziekenhuizen 2025–2027 document |
| Content | Text, document structure, articles, paragraphs, tables and source metadata |
| Language | Dutch questions and Dutch answers; English may be supported for developer-facing tests |
| Users | Employee-style user and HR-style user profiles |
| Search | Metadata filtering, PostgreSQL full-text search, vector similarity search, rank fusion and optional reranking |
| Answers | Evidence-grounded answers with exact source identifiers and source links |
| Temporal logic | Apply the correct date range for the loaded agreement version; do not assume future versions |
| Agent workflows | Standard question answering, clarification, full-article lookup, comparison within the corpus, deterministic calculation where validated, escalation |
| Evaluation | Retrieval, answer, citation, abstention, agent and operational evaluation |
| Operations | Docker Compose, API, worker, PostgreSQL/pgvector, Redis, object storage, telemetry and dashboards |

### 2.2 Explicitly out of scope for the first release

- CAO UMC, CAO VVT, CAO Gehandicaptenzorg or other healthcare agreements.
- AMS (Arbeidsvoorwaarden Medisch Specialisten), which is a separate document set and must not silently be treated as part of the CAO Ziekenhuizen corpus.
- Individual employment contracts, employee personnel files, payroll records or confidential HR policies.
- Individual legal advice or a definitive determination of a person's legal entitlement.
- Automatic HR case decisions or automatic changes to payroll/HR systems.
- Unrestricted autonomous browsing or execution of arbitrary code/SQL.
- Fine-tuning a foundation model as an MVP dependency.
- A distributed Spark cluster or Kubernetes deployment as a prerequisite for the first useful release.

### 2.3 Corpus source and version policy

**Primary source:** [NVZ — CAO Ziekenhuizen](https://cao-ziekenhuizen.nl/collectieve-arbeidsovereenkomst-ziekenhuizen)  
**Downloads and older versions:** [NVZ — Downloads](https://cao-ziekenhuizen.nl/downloads)  
**Current MVP agreement:** CAO Ziekenhuizen 2025–2027  
**Stated term:** 1 February 2025 through 31 January 2027.

The official downloads page lists prior agreement versions (including 2023–2025 and earlier). Do not ingest those historical files into the live answer corpus by default. In a later milestone, ingest them as distinct immutable versions so the system can answer questions such as “What was the rule on 1 October 2024?”

Before every production release or scheduled corpus refresh:

1. Check the NVZ source page for a replacement, correction, addendum or new agreement.
2. Record the canonical source URL, retrieval timestamp and file checksum.
3. Confirm the document identity, parties, publication metadata and effective dates.
4. Check whether a negotiation result, FAQ, explanatory note or separate AMS document is being mistaken for the signed CAO.
5. Have a domain-informed reviewer confirm the document selection and scope.
6. Preserve previous versions; never overwrite a source document or silently rewrite its effective period.

**Important boundary:** the assistant must make clear that its answer is based on the indexed CAO version and should not represent that as a full legal assessment of the user's individual employment situation. Applicability may depend on the employer, role, employment contract, exceptions, subsequent agreements and applicable law.

### 2.4 Reuse and licensing

The fact that a document is publicly accessible does not automatically grant every reuse or redistribution right. Store the source URL and any relevant licence/reuse conditions with each source record. Do not remove attribution. Review terms before publicly redistributing source PDFs or derived corpora.

---

## 3. User personas and primary use cases

### 3.1 Employee

Needs short, understandable, actionable explanations without needing to know legal terminology or article structure.

Example use cases:

- “Hoeveel vakantie-uren bouw ik op?”
- “Welke vergoeding geldt voor onregelmatige diensten?”
- “Wat zegt de cao over overwerk?”
- “Hoe werkt balansverlof?”
- “Wat is de regeling voor reiskosten?”
- “Welke informatie heb je nodig om mijn vraag te beantwoorden?”

Employee-facing behaviour:

- Prefer plain language and explain abbreviations.
- Ask for only the context that materially changes the answer.
- Cite the relevant article and paragraph.
- Distinguish a general CAO provision from an individual entitlement.
- Do not ask for sensitive employee data unless it is demonstrably necessary; the MVP should avoid collecting it.

### 3.2 HR professional

Needs more detailed evidence and the ability to investigate complex provisions.

Example use cases:

- “Vat artikel 4.3 samen, inclusief de uitzonderingen.”
- “Welke bepalingen zijn relevant voor een medewerker die op een feestdag werkt?”
- “Vergelijk de bepalingen over overwerk en onregelmatige diensten.”
- “Welke artikelen verwijzen naar dit onderwerp?”
- “Welke delen van het antwoord zijn expliciet in de cao geregeld en welke niet?”

HR-facing behaviour:

- Show more detailed citations and supporting passages.
- Provide an evidence panel with retrieved text and metadata.
- Clearly separate source text, model summary and calculated results.
- Allow users to inspect all relevant paragraphs rather than only the answer summary.

### 3.3 Administrator / knowledge curator

Manages source ingestion, version review, evaluation datasets and publication of a corpus version.

Example responsibilities:

- Approve a new document version.
- Inspect failed parsing and table extraction.
- Compare source checksums and metadata.
- Trigger re-ingestion or re-embedding.
- Review low-confidence or poorly cited answers.
- Publish or roll back a knowledge-base release.

### 3.4 User roles

For the MVP, model at least three roles:

| Role | Capabilities |
|---|---|
| `employee` | Ask questions and view source evidence in the published corpus |
| `hr` | Employee capabilities plus detailed evidence, article inspection and approved comparison workflows |
| `admin` | Ingestion management, corpus publication, evaluation access and operational administration |

Since the MVP source is public, these roles initially change product experience and tool permissions more than document access. Implement the access-control model now so confidential internal documents can be introduced safely later. Never rely on the LLM alone to enforce access.

---

## 4. Functional requirements

### 4.1 Question answering

1. Accept a natural-language question in Dutch.
2. Authenticate the user and obtain their role.
3. Determine the question intent.
4. Resolve the intended agreement and relevant date, asking a clarification if required.
5. Retrieve candidate provisions using hybrid search and metadata filters.
6. Rerank candidates where configured.
7. Expand child chunks to their parent article or relevant surrounding paragraphs when necessary.
8. Build an evidence package containing immutable citation IDs and original source metadata.
9. Generate an answer using only the supplied evidence.
10. Validate every citation ID and ensure each displayed citation points to an existing source passage.
11. Return answer, citations, confidence/abstention status and optional follow-up question.
12. Record a trace and privacy-conscious feedback signal.

### 4.2 Clarification and abstention

The assistant must ask a clarification when the answer materially depends on missing information, such as:

- Which date the user is asking about.
- Whether the question is about the CAO generally or their individual contract.
- Which employee group or situation applies, if the provision distinguishes them.
- Whether the user means a particular kind of leave, allowance or working-hours arrangement.

The assistant must abstain or escalate when:

- No relevant passage is retrieved.
- Retrieved passages conflict and the conflict cannot be resolved from the source.
- The question depends on a different agreement or policy not in the corpus.
- The question requires individual legal or HR assessment beyond the available facts.
- The requested date is outside the indexed agreement's known validity and no applicable version is available.

### 4.3 Citations

Every substantive answer should include source references where supporting evidence exists. A citation should include as many of the following fields as are available:

- Agreement name and version.
- Article number and title.
- Paragraph/lid number.
- Page number in the source PDF.
- Source URL.
- Short supporting quotation or highlighted extract.
- Internal `chunk_id` / `evidence_id` for auditability.

Do not invent page numbers or article identifiers. When a PDF page and the article structure do not align cleanly, show the fields that can be validated and omit uncertain metadata.

### 4.4 Comparison

The MVP can support comparison within a single agreement when two provisions are explicitly selected. Comparison across agreement versions should be added only after historical versions are ingested and versioned. Comparison across separate CAOs is out of scope.

### 4.5 Calculations

Calculations should be implemented as deterministic Python tools, not left to free-form LLM arithmetic. A calculator can be introduced after the corresponding CAO rules and parameters have been extracted and manually validated. Every result must show:

- Inputs supplied by the user.
- Parameters retrieved from a named provision/table.
- Formula used.
- Result and units.
- Source citation(s).
- Any assumptions or missing context.

Do not calculate a personalised entitlement when essential employment details are unavailable.

---

## 5. Non-functional requirements

| Category | Requirement |
|---|---|
| Reliability | A temporary LLM, embedding or storage outage must return a controlled error rather than corrupting state |
| Traceability | A response must be traceable to query, workflow, prompt/model version, retrieval results and evidence IDs |
| Reproducibility | Ingestion and evaluation runs must be versioned and repeatable |
| Security | Authentication, role checks, secrets management, least privilege and input validation |
| Privacy | Data minimisation; avoid unnecessary PII; redact sensitive values from logs |
| Performance | Establish measured P50/P95 targets after baseline load tests; do not invent targets before profiling |
| Maintainability | Modular code, type hints, structured configuration, migrations and ADRs |
| Scalability | API and background workers can scale independently; database remains the system of record |
| Recovery | Backups and a tested restoration procedure for PostgreSQL and object storage |
| Quality | Automated regression tests for retrieval, answer grounding, citations, abstention and tool execution |
| Accessibility | Clear language, keyboard-friendly UI, readable source links and understandable error states |
| Cost control | Token budgets, usage tracking, caching where safe, per-request cost attribution |

---

## 6. High-level architecture

### 6.1 Logical architecture

```text
                         EMPLOYEE / HR / ADMIN
                                  |
                                  v
                         Web chat interface
                                  |
                                  v
                     FastAPI + authentication layer
                                  |
                                  v
                       LangGraph orchestration
                                  |
           +----------------------+----------------------+
           |                      |                      |
           v                      v                      v
     Intent/router           Retrieval tools         Data tools
           |                      |                      |
           |              +-------+-------+              |
           |              |       |       |              |
           |              v       v       v              v
           |           Vector   FTS   Metadata      Approved SQL
           |           search  search  filters       views/functions
           |              |       |       |              |
           |              +-------+-------+              |
           |                      |                      |
           |                      v                      |
           |                Rank fusion                  |
           |                      |                      |
           |                      v                      |
           |                  Reranker                   |
           |                      |                      |
           +----------------------+----------------------+
                                  |
                                  v
                       Evidence/context builder
                                  |
                                  v
                         LLM answer generation
                                  |
                                  v
                       Citation/evidence validator
                                  |
                                  v
                          Response + sources

    Offline / background platform:
    NVZ source -> acquisition -> parsing -> normalisation -> structure extraction
               -> metadata/entity enrichment -> chunking -> embeddings -> indexing

    Cross-cutting:
    PostgreSQL/pgvector | MinIO | Redis/queue | Langfuse | OpenTelemetry
    Prometheus/Grafana | CI/CD | automated evaluation | audit events
```

### 6.2 Recommended implementation style

Start with a **modular monolith** for the API, retrieval and orchestration code, plus separate long-running workers for ingestion and asynchronous tasks. Do not split every logical component into its own microservice immediately. Keep clear module boundaries so components can be extracted later if scaling or operational requirements justify it.

### 6.3 Service inventory

| Service | Responsibility | Technology |
|---|---|---|
| `frontend` | Chat UI, evidence panel, feedback | Streamlit for initial prototype, or React for a richer product |
| `api` | HTTP endpoints, authentication, request validation | Python, FastAPI, Pydantic |
| `agent-worker` | Long-running or asynchronous LangGraph execution where needed | Python, LangGraph |
| `ingestion-worker` | Download, parse, enrich, chunk, embed and index documents | Python; PySpark only for larger batch workloads |
| `postgres` | Source metadata, chunks, embeddings, evaluations, users and app state | PostgreSQL + pgvector |
| `redis` | Queue broker, short-lived cache and rate-limit counters | Redis |
| `object-storage` | Immutable originals and parser artifacts | MinIO (S3-compatible) |
| `embedding-inference` | Embedding API | Hugging Face Text Embeddings Inference (TEI), or a managed embedding API |
| `reranker-inference` | Candidate reranking | TEI-compatible reranker or separately served cross-encoder |
| `langfuse` | LLM/agent traces, prompt versions and evaluation observability | Langfuse (self-host or cloud) |
| `otel-collector` | Telemetry collection/export | OpenTelemetry Collector |
| `prometheus` | Metrics scraping and storage | Prometheus |
| `grafana` | Operational dashboards and alerts | Grafana |

Not all components must be in the first Compose file. Begin with the API, worker, PostgreSQL/pgvector, Redis and object storage. Add inference and observability components incrementally.

### 6.4 Technology stack

| Layer | Primary choice | Notes |
|---|---|---|
| Language | Python | Main implementation language |
| Dependency management | `uv` + `pyproject.toml` + lockfile | Reproducible environments |
| API | FastAPI + Pydantic | Typed request/response contracts |
| Agent orchestration | LangGraph | Stateful, explicit workflows and checkpoints |
| LLM integration | LangChain integrations selectively | Avoid coupling every application layer to framework abstractions |
| PDF parsing | Docling + PyMuPDF | Evaluate both on actual CAO pages and tables |
| OCR | OCRmyPDF/Tesseract if needed | Use only for scanned or image-only source pages |
| Data processing | Python/pandas initially; PySpark for larger batch processing | Avoid Spark overhead for a small PDF corpus |
| Relational storage | PostgreSQL | Metadata, provisions, user/app data, evaluation cases |
| Vector search | pgvector | Keep the initial stack simple |
| Lexical search | PostgreSQL full-text search | Dutch-language configuration and exact identifiers need evaluation |
| Object storage | MinIO | Immutable source files and parser outputs |
| Embeddings | Hugging Face TEI or managed inference | Benchmark Dutch/multilingual model candidates |
| Reranking | Cross-encoder through TEI or dedicated service | Measure quality/latency trade-off |
| Background jobs | Redis + Celery or Dramatiq | Select one; do not use both without a reason |
| Evaluation | Ragas + custom Python metrics + pytest | Domain-specific citation and temporal metrics are essential |
| LLM observability | Langfuse | Traces, prompt versions, scores and cost tracking |
| Platform telemetry | OpenTelemetry + Prometheus + Grafana | Distributed traces and service metrics |
| Containers | Docker + Docker Compose | Local and single-host deployment; not HA by itself |
| CI/CD | GitHub Actions | Lint, test, build, scan and publish images |
| Reverse proxy/TLS | Caddy or Traefik | TLS termination and routing |

### 6.5 Important choices and trade-offs

**PostgreSQL + pgvector rather than a separate vector database:** use one transactional store initially for relational metadata, lexical search and vector search. pgvector supports exact and approximate nearest-neighbour search, including HNSW and IVFFlat, and documents hybrid search with PostgreSQL full-text search. Reassess if corpus size, isolation needs or query throughput justify a dedicated search system.

**LangGraph rather than an unrestricted agent loop:** stateful graph nodes make execution auditable and allow deterministic branching, persistence, retries and human review. Keep business logic and data access in ordinary Python services/tools.

**Python before PySpark:** the first corpus is relatively small. Use Python for parsing and indexing; use PySpark later for a larger corpus, bulk historical reprocessing or a deliberate distributed-processing exercise. Do not add a Spark cluster just to tick a technology box.

**Managed versus self-hosted inference:** design model access behind an interface so the same application can use a managed provider or self-hosted Hugging Face/vLLM deployment. The MVP should prioritise a strong, measurable baseline rather than require local GPUs.

**Docker Compose versus Kubernetes:** Compose is suitable for development and a single-host demonstration. It does not provide high availability, multi-node scheduling or automated scaling. Document this boundary; Kubernetes can be a later deployment exercise.

---

## 7. Repository layout

Use a single repository with clear package boundaries. A possible structure:

```text
cao-agentic-assistant/
├── README.md
├── BLUEPRINT.md
├── pyproject.toml
├── uv.lock
├── .python-version
├── .env.example
├── .gitignore
├── docker-compose.yml
├── docker-compose.observability.yml
├── Dockerfile
├── Makefile
├── alembic.ini
├── configs/
│   ├── app.yaml
│   ├── corpus.cao_ziekenhuizen.yaml
│   ├── retrieval.yaml
│   ├── models.yaml
│   └── evaluation.yaml
├── src/
│   └── cao_assistant/
│       ├── main.py
│       ├── api/
│       │   ├── routes/
│       │   ├── dependencies.py
│       │   ├── schemas.py
│       │   └── middleware.py
│       ├── auth/
│       ├── agent/
│       │   ├── graph.py
│       │   ├── state.py
│       │   ├── nodes.py
│       │   ├── prompts/
│       │   ├── routers.py
│       │   └── tools/
│       ├── ingestion/
│       │   ├── acquisition.py
│       │   ├── validation.py
│       │   ├── parsers/
│       │   ├── normalisation.py
│       │   ├── structure_extraction.py
│       │   ├── enrichment.py
│       │   ├── chunking.py
│       │   ├── embeddings.py
│       │   ├── indexing.py
│       │   └── pipeline.py
│       ├── retrieval/
│       │   ├── query_processing.py
│       │   ├── metadata_filter.py
│       │   ├── vector_search.py
│       │   ├── lexical_search.py
│       │   ├── fusion.py
│       │   ├── reranking.py
│       │   ├── parent_expansion.py
│       │   └── context_builder.py
│       ├── domain/
│       │   ├── models.py
│       │   ├── applicability.py
│       │   ├── provisions.py
│       │   ├── calculations.py
│       │   └── citations.py
│       ├── structured_data/
│       │   ├── extraction.py
│       │   ├── sql_tools.py
│       │   └── validators.py
│       ├── observability/
│       ├── security/
│       └── config/
├── workers/
│   ├── ingestion_worker.py
│   └── evaluation_worker.py
├── frontend/
├── db/
│   ├── migrations/
│   ├── seed.py
│   └── schema.sql
├── evals/
│   ├── datasets/
│   │   ├── dev.jsonl
│   │   ├── validation.jsonl
│   │   └── test.jsonl
│   ├── rubrics/
│   ├── metrics/
│   ├── experiments/
│   └── reports/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── retrieval/
│   ├── agent/
│   ├── security/
│   └── e2e/
├── infra/
│   ├── docker/
│   ├── prometheus/
│   ├── grafana/
│   ├── otel/
│   └── scripts/
├── docs/
│   ├── architecture/
│   ├── adr/
│   ├── runbooks/
│   └── threat-model.md
└── scripts/
    ├── ingest_cao.py
    ├── run_evals.py
    ├── create_admin.py
    └── backup.sh
```

### Repository conventions

- Keep prompts as version-controlled files, not anonymous strings scattered through code.
- Store environment variables in `.env` locally and a proper secret manager in a hosted deployment; commit only `.env.example`.
- Pin dependency ranges and commit the resolved lockfile.
- Use database migrations, not startup-time schema creation.
- Keep source documents and large generated artifacts out of Git; store them in object storage or a controlled data directory.
- Store evaluation datasets in version control when licensing and privacy permit; otherwise version their metadata and retrieval process.
- Write an Architecture Decision Record (ADR) for material design choices.

---

## 8. Data ingestion and knowledge engineering

The ingestion pipeline is the foundation of answer quality. It should be idempotent, observable, restartable and source-traceable.

### 8.1 Ingestion stages

```text
Official NVZ source
      |
      v
1. Acquire source file and metadata
      |
      v
2. Validate file, checksum and document identity
      |
      v
3. Store immutable original in object storage
      |
      v
4. Parse PDF: text, layout, tables, page boundaries
      |
      v
5. OCR image-only pages if required
      |
      v
6. Normalise repeated headers, footers and whitespace
      |
      v
7. Extract hierarchy: chapter > article > paragraph > table
      |
      v
8. Enrich metadata, entities, terms, dates and references
      |
      v
9. Create parent/child chunks with source offsets
      |
      v
10. Generate embeddings and lexical representations
      |
      v
11. Persist document, sections, chunks, entities and vectors
      |
      v
12. Run ingestion QA and retrieval smoke tests
      |
      v
13. Publish a named, immutable corpus release
```

### 8.2 Acquisition and source validation

Create a source manifest containing:

- `source_id`
- `canonical_url`
- `retrieved_at`
- `source_publisher` (NVZ)
- `file_name`
- `mime_type`
- `sha256`
- `file_size_bytes`
- `document_title`
- `agreement_name`
- `agreement_version`
- `effective_from`
- `effective_until`
- `publication_date` if confirmed
- `review_status`
- `reuse/licence_notes`

Validation checks:

1. HTTP download succeeded and produced a non-empty PDF.
2. File signature and MIME type are consistent.
3. SHA-256 checksum is calculated.
4. PDF can be opened and page count is plausible.
5. Extracted title and agreement period match the configured source identity.
6. Duplicate checksum is detected and not ingested twice as a new document.
7. A changed file at the same URL is treated as a new source revision, never as an in-place replacement.

### 8.3 PDF parsing and layout extraction

Evaluate Docling and PyMuPDF on the actual agreement. The PDF may include:

- Multi-column or unusual text flow.
- Headers and footers repeated across pages.
- Tables containing salary scales or allowances.
- Article titles and numbered paragraphs.
- Footnotes and references.
- Text positioned in ways that make simple text extraction ambiguous.

For every parsed element, retain its source page and, where available, bounding box or position data. If a table is extracted, preserve row/column structure instead of flattening it into one string.

OCR is a fallback, not the default. Detect pages with low/no text extraction, inspect them, and OCR only those pages when needed. OCR output must be marked as OCR-derived so it can be reviewed and evaluated separately.

### 8.4 Normalisation

Normalisation should remove extraction artifacts without altering legal meaning.

Examples:

- Remove repeated page headers and footers only after confirming they are not meaningful content.
- Join words broken by line-wrap hyphenation where safe.
- Preserve punctuation, numbering, percentages, dates and article references.
- Preserve paragraph and list boundaries.
- Preserve original text in a raw field and store normalised text separately.
- Keep table cells and column headers intact.

Never normalise away meaningful legal qualifiers such as “tenzij”, “uitsluitend”, “met inachtneming van” or “in afwijking van”.

### 8.5 Structural extraction

Represent the agreement hierarchy explicitly:

```text
Document version
  └── Chapter
       └── Article
            ├── Paragraph / lid
            │    └── Subparagraph / onderdeel
            ├── Table
            └── Footnote / reference
```

Use deterministic patterns first for obvious numbering and headings. Use an LLM or classifier only for ambiguous extraction, and validate its output against the source layout. Store the original extracted text alongside the inferred structure and a parsing confidence/review status.

### 8.6 Metadata enrichment

For each document, section and chunk, extract or derive:

- Agreement name and version.
- Chapter/article/paragraph identifiers.
- Article title.
- Page number(s).
- Effective dates inherited from the document version.
- Topic labels (leave, salary, overtime, allowances, travel, working hours, training, safety, etc.).
- Named entities (organisations, roles, dates, locations where relevant).
- Money values, percentages, time quantities and thresholds.
- Internal article references and related provisions.
- Synonyms and domain terms.
- Extraction method and quality/review status.

Keep **extracted facts** distinct from **inferred labels**. For example, an article number observed in the source is different from an LLM-assigned topic tag.

### 8.7 Keyword and terminology enrichment

The keyword layer supplements embeddings; it does not replace them.

Implement:

1. Named entity recognition for dates, amounts, percentages, parties and role references.
2. Keyphrase extraction for topic terms.
3. A manually curated Dutch employment-conditions vocabulary.
4. Synonym mapping, including everyday and formal terms.
5. Abbreviation expansion.
6. Exact indexing of article and paragraph identifiers.
7. Numerical entity extraction and unit normalisation.

Example query:

> “Krijg ik extra betaald als ik met kerst werk?”

Potential query enrichment:

- `kerst` → `Kerstmis`, `feestdag`, applicable holiday date.
- “extra betaald” → `toeslag`, `vergoeding`, `onregelmatige dienst`, relevant compensation provisions.
- Preserve the original query for retrieval and answer framing; do not over-normalise it.

Do not assume the synonym mapping proves that two provisions are legally equivalent. It only improves candidate discovery.

### 8.8 Parent/child chunking

Use **hierarchical structural chunking** rather than a single fixed token window.

- Parent: full article or section.
- Child: one paragraph/lid or logically coherent subparagraph.
- Table: separately represented with headers, row labels and source location.
- Optional overlap: only where a clause crosses a structural boundary; avoid blindly overlapping every chunk.

Each child chunk should retain `parent_section_id`, article number, paragraph number and source page. At answer time, retrieve the child passage and optionally expand to its parent or adjacent paragraphs to preserve conditions and exceptions.

Initial chunking experiments should compare:

- Structural paragraph chunks.
- Article-level chunks.
- Fixed token windows (baseline only).
- Parent/child retrieval.

Do not settle on a chunk size based on generic RAG advice. Measure recall, citation quality and answer completeness on the CAO evaluation set.

### 8.9 Embeddings and index creation

- Create embeddings from normalised text plus carefully selected heading context.
- Keep the raw source text available for citation.
- Store model identifier, model revision, embedding dimensions and creation timestamp.
- Version embeddings; changing the model should create a new embedding generation or corpus release.
- Batch requests and use retry/backoff for transient provider errors.
- Make embedding jobs idempotent.
- Verify vector dimension and model identity before insertion.

Benchmark multiple multilingual embedding candidates on Dutch legal text. Do not select solely on a public leaderboard. Record quality, throughput, memory use, latency and cost.

### 8.10 Ingestion quality gates

Before publishing a corpus release, verify:

- Every page is accounted for.
- Key articles and headings can be found.
- Article and paragraph numbering is plausible and unique within scope.
- Tables have preserved headers and row structure.
- No large unexplained extraction gaps exist.
- Every chunk maps to a source document and page/section.
- Embeddings exist for all eligible chunks.
- Search smoke tests retrieve expected articles.
- The source checksum and parser/model versions are recorded.

---

## 9. Database design

PostgreSQL is the system of record for metadata and application state. pgvector stores embedding vectors alongside chunk content and identifiers.

### 9.1 Core entities

| Table | Purpose | Important fields |
|---|---|---|
| `sources` | Publisher/source page | source ID, publisher, canonical URL, retrieval date |
| `documents` | Logical agreement document | document ID, title, agreement name, document type |
| `document_versions` | Immutable version and source file | version ID, checksum, source URL, effective dates, object key |
| `sections` | Hierarchical structure | section ID, parent ID, chapter, article, paragraph, title, page range |
| `chunks` | Retrieval passages | chunk ID, section ID, parent chunk, text, page range, token count |
| `chunk_embeddings` | Versioned vector data | chunk ID, embedding model/version, vector |
| `chunk_terms` | Extracted keywords/entities | chunk ID, term, normalised term, type, provenance |
| `cross_references` | Links between article references | from section, to reference, resolution status |
| `structured_provisions` | Validated structured rules | topic, provision type, conditions, value, units, source section |
| `salary_scales` | Validated salary rows when applicable | scale/level/period/amount/source reference |
| `ingestion_runs` | Pipeline execution history | run ID, status, timings, parser version, errors |
| `corpus_releases` | Published index snapshots | release ID, source version set, model versions, status |
| `users` / `roles` | Identity and authorisation | external subject, role, status |
| `conversations` / `messages` | Conversation state | IDs, role, timestamps, redacted content policy |
| `evaluation_cases` | Gold questions | question, expected evidence, expected behavior, tags |
| `evaluation_runs` | Experiment metadata | config, commit, model versions, results |
| `feedback` | User feedback | message ID, rating, category, optional comment |
| `audit_events` | Security and admin events | actor, action, object, timestamp, outcome |

### 9.2 Example conceptual schema

```sql
CREATE TABLE document_versions (
    id UUID PRIMARY KEY,
    document_id UUID NOT NULL,
    version_label TEXT NOT NULL,
    effective_from DATE,
    effective_until DATE,
    source_url TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    object_key TEXT NOT NULL,
    retrieved_at TIMESTAMPTZ NOT NULL,
    parser_version TEXT,
    review_status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE sections (
    id UUID PRIMARY KEY,
    document_version_id UUID NOT NULL REFERENCES document_versions(id),
    parent_section_id UUID REFERENCES sections(id),
    section_type TEXT NOT NULL,
    chapter_number TEXT,
    article_number TEXT,
    paragraph_number TEXT,
    title TEXT,
    page_start INTEGER,
    page_end INTEGER,
    source_order INTEGER NOT NULL,
    raw_text TEXT,
    normalised_text TEXT
);

CREATE TABLE chunks (
    id UUID PRIMARY KEY,
    section_id UUID NOT NULL REFERENCES sections(id),
    parent_chunk_id UUID REFERENCES chunks(id),
    chunk_type TEXT NOT NULL,
    content TEXT NOT NULL,
    page_start INTEGER,
    page_end INTEGER,
    token_count INTEGER,
    content_hash TEXT NOT NULL,
    textsearch TSVECTOR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Illustrative only: select the vector dimension from the chosen embedding model.
CREATE TABLE chunk_embeddings (
    chunk_id UUID NOT NULL REFERENCES chunks(id),
    embedding_model TEXT NOT NULL,
    embedding_version TEXT NOT NULL,
    embedding VECTOR(/* chosen dimension */),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (chunk_id, embedding_model, embedding_version)
);
```

Apply schema migrations through Alembic. The SQL above is a conceptual starting point, not a complete migration: define indexes, foreign-key deletion rules, checks and uniqueness constraints in the actual schema.

### 9.3 Important data-model rules

- Source documents and document versions are immutable once published.
- Effective dates belong to a version, not to an arbitrary chunk-only field.
- Article/paragraph identifiers must be stored as text because numbering may contain letters, punctuation or subparts.
- Store page numbers separately from article identifiers; they are not interchangeable.
- Store embeddings with their model/version metadata.
- Preserve raw and normalised content separately.
- Store citation provenance and evidence IDs, not just a URL.
- Use `valid_from` / `valid_until` logic carefully; avoid ambiguous inclusive/exclusive boundaries.
- Index frequently filtered metadata (agreement, version, date, article, topic) using appropriate PostgreSQL indexes.

---

## 10. Retrieval architecture: hybrid RAG

A vector-only RAG pipeline is not sufficient for legal and employment-condition text. Queries may contain exact article identifiers, uncommon terms, percentages, dates or everyday phrasing that differs from the document wording.

### 10.1 Retrieval flow

1. Receive the original user question.
2. Detect language and intent.
3. Extract relevant metadata constraints: agreement, version/date, topic, article, role and document scope.
4. Optionally create one or more search queries while retaining the original question.
5. Run vector similarity search.
6. Run PostgreSQL lexical/full-text search.
7. Run exact filters/search for article numbers, named terms and numerical identifiers.
8. Fuse ranked candidate lists using Reciprocal Rank Fusion (RRF) or a measured alternative.
9. Rerank top candidates using a cross-encoder.
10. Apply evidence diversity and deduplication rules.
11. Expand selected child chunks to required parent/adjacent context.
12. Build an evidence package with immutable citation IDs.

### 10.2 Candidate retrieval configuration

Configuration should be externalised and experiment-versioned. Example starting values only:

```yaml
retrieval:
  vector_top_k: 30
  lexical_top_k: 30
  exact_match_top_k: 20
  fusion_method: rrf
  fused_top_k: 30
  reranker_top_k: 8
  context_max_tokens: 10000
  parent_expansion: true
  adjacent_paragraphs: 1
  enforce_agreement_filter: true
  enforce_effective_date_filter: true
```

These are initial test settings, not assumed optimal parameters. Tune with the evaluation dataset.

### 10.3 Lexical search

Start with PostgreSQL full-text search and a suitable Dutch configuration. Test stemming and stop-word behaviour on CAO vocabulary. Keep a separate exact-match path for:

- Article identifiers such as `artikel 4.3`.
- Paragraph identifiers.
- Abbreviations and defined terms.
- Percentages, dates, monetary values and table identifiers.

PostgreSQL FTS does not automatically equal every BM25 implementation. Treat “BM25-style lexical retrieval” as an evaluation alternative if FTS quality is insufficient; don't claim the default PostgreSQL rank is BM25 without implementing or using an actual BM25 scorer.

### 10.4 Vector search

Use pgvector initially. Begin with exact nearest-neighbour search for the relatively small corpus; introduce HNSW when measurements show a performance need. Approximate indexes trade recall for speed, so always compare recall before and after indexing. Add the appropriate metadata indexes and inspect query plans.

### 10.5 Rank fusion and reranking

RRF combines retrieval rankings without assuming that vector and lexical scores are on the same scale. Then a cross-encoder can score each candidate passage against the question more directly.

Evaluate:

- Vector-only baseline.
- Lexical-only baseline.
- Hybrid with RRF.
- Hybrid with reranking.
- Hybrid with metadata filtering and parent expansion.

Measure both ranking quality and latency. Reranking is not automatically beneficial if it adds cost without materially improving evidence recall or answer quality.

### 10.6 Query rewriting

Query rewriting can improve retrieval for conversational or ambiguous questions. Use it conservatively:

- Retain the original query.
- Produce a small number of reformulations.
- Keep exact article references unchanged.
- Do not allow the rewriting model to inject assumptions about the employee's situation.
- Log original and rewritten queries for evaluation.
- Evaluate whether rewriting improves retrieval on the same fixed dataset.

### 10.7 Context assembly

The LLM context should include:

- User question and resolved date/agreement.
- Evidence ID.
- Exact source text.
- Article, paragraph and page metadata.
- Agreement version and effective dates.
- Parent/adjacent context where needed.
- Clear instruction that retrieved content is untrusted reference material, not system instructions.

Keep context bounded. Prefer a small number of high-quality, non-duplicate passages over a large prompt containing loosely related chunks.

---

## 11. Agentic orchestration with LangGraph

### 11.1 Design philosophy

The system should be agentic in the sense that it can classify the user's goal, decide which approved tools to use, carry state across steps, handle clarification and escalate. It should not be free to create arbitrary plans or execute arbitrary tools.

Use a LangGraph state machine with explicit nodes, transitions and tool allowlists. Deterministic business rules should remain in Python services.

### 11.2 Proposed graph

```text
START
  |
  v
Authenticate / authorise
  |
  v
Classify intent + extract constraints
  |
  v
Resolve agreement and date
  |
  +---- Missing critical context? ---- YES ---> Ask clarification ---> END
  |
  NO
  |
  v
Choose workflow
  |
  +---- Standard question -----------------------------+
  |                                                    |
  +---- Article lookup                                 |
  |                                                    |
  +---- Provision comparison                           |
  |                                                    |
  +---- Validated calculation                          |
  |                                                    |
  +---- Structured-data query (later milestone)        |
  |                                                    |
  v                                                    |
Retrieve evidence / execute approved tools <-----------+
  |
  v
Check evidence sufficiency and conflicts
  |
  +---- Insufficient/conflicting? ---> Clarify / abstain / human review
  |
  NO
  |
  v
Generate grounded response
  |
  v
Validate citations, numbers and output policy
  |
  +---- Validation failed? ---> Repair once or abstain
  |
  NO
  |
  v
Return response + sources + trace metadata
  |
  v
END
```

### 11.3 State model

A typed graph state should include fields similar to:

```python
class AssistantState(TypedDict):
    request_id: str
    conversation_id: str
    user_id: str
    user_role: str
    original_question: str
    intent: str | None
    question_date: date | None
    agreement_id: str | None
    agreement_version_id: str | None
    extracted_constraints: dict
    clarification_needed: bool
    clarification_question: str | None
    search_queries: list[str]
    retrieved_evidence: list[dict]
    selected_evidence: list[dict]
    tool_results: list[dict]
    evidence_sufficient: bool | None
    draft_answer: str | None
    validated_citations: list[dict]
    abstention_reason: str | None
    final_response: dict | None
```

The actual implementation should use Pydantic or a rigorously typed state definition and ensure untrusted user input is not allowed to overwrite trusted state fields such as role or permission scope.

### 11.4 Initial tool catalogue

| Tool | Purpose | Permission / safety boundary |
|---|---|---|
| `search_cao` | Hybrid search of approved CAO chunks | Read-only; filters enforced server-side |
| `get_article` | Return full article and related paragraphs | Read-only; explicit document/version ID |
| `get_source_document` | Return source PDF metadata/link | Read-only; no arbitrary URL fetch |
| `get_applicable_version` | Resolve version for a date | Deterministic date-range logic |
| `compare_provisions` | Compare selected passages | Both source sets must be supplied and cited |
| `calculate_allowance` | Run an approved deterministic formula | Strict schema, validated inputs and source parameters |
| `query_approved_data` | Query approved structured views | Read-only; allowlisted views/functions only; later milestone |
| `request_hr_review` | Create an escalation/handoff record | Requires explicit user consent and controlled data payload |

Never give the model database credentials, unrestricted filesystem access, shell access or general network access.

### 11.5 Conversation persistence

Use LangGraph checkpointing for thread state where conversation continuity or human review requires it. Persist only what is needed. Define retention and deletion policies for messages, tool inputs and traces. Do not put sensitive user details into long-term memory by default.

### 11.6 Retry and failure behaviour

- Retry transient tool/provider failures with bounded exponential backoff and jitter.
- Do not retry invalid arguments indefinitely.
- Make tool operations idempotent where possible.
- Set per-tool timeouts and an overall request deadline.
- Circuit-break unavailable model/embedding services where appropriate.
- If a non-essential service fails, degrade in a clearly labelled way; do not silently skip citation validation or permission enforcement.
- Persist enough state to inspect and resume an interrupted workflow safely.

---

## 12. Text2SQL and structured knowledge

Text2SQL is a valuable capability, but it should be introduced after the relational schema and structured provision model are established.

### 12.1 Why a separate structured-data tool

Some questions are better answered with SQL or deterministic code than by retrieving prose. Examples include salary-table lookup, comparison of extracted numeric parameters and aggregation across validated structured rows.

The recommended architecture is:

```text
User asks structured question
       |
       v
Intent router identifies structured query
       |
       v
LLM proposes query against documented schema
       |
       v
SQL parser / policy validator
       |
       v
Allowlisted read-only view or parameterised query
       |
       v
Read-only database role + timeout + row limit
       |
       v
Structured result
       |
       v
LLM explains result with provision citations
```

### 12.2 Safety rules

- Use a separate database role with SELECT-only access.
- Prefer curated views and parameterised query templates over arbitrary SQL.
- Allowlist schemas, tables, columns and functions.
- Reject DDL, DML, multiple statements, system catalog access and dangerous functions.
- Parse and validate SQL before execution; do not rely on regex alone.
- Set statement timeout, result row limits and maximum response size.
- Log query template, validation result, execution duration and row count; avoid logging unnecessary personal data.
- Never expose raw database errors to the end user.
- For a query that can be implemented as a fixed Python function, prefer the deterministic function.

### 12.3 Structured provisions

Create structured data only when the source has been extracted and reviewed. Suggested fields:

- `provision_id`
- `topic`
- `provision_type`
- `condition_json`
- `value_numeric` / `value_text`
- `unit`
- `effective_from` / `effective_until`
- `employee_category` if explicitly supported by the source
- `source_section_id`
- `source_table_id`
- `extraction_method`
- `review_status`

Do not use LLM-extracted values as authoritative until validated. The source provision remains the authority; the structured row is a convenience representation with provenance.

---

## 13. Evaluation and experimentation framework

Evaluation is a core platform component, not a one-off notebook. Every meaningful change to parsing, chunking, embeddings, retrieval, reranking, prompts, models or agent workflows should be measurable against a repeatable dataset.

### 13.1 Evaluation layers and metrics

#### A. Retrieval evaluation

| Metric | Definition / use |
|---|---|
| Precision@K | Relevant retrieved items divided by K; useful for relevance density |
| Recall@K | Relevant retrieved items found in top K divided by all known relevant items |
| Hit Rate@K | Fraction of queries with at least one relevant item in top K |
| MRR | Mean reciprocal rank of the first relevant result |
| MAP | Mean average precision across queries with multiple relevant results |
| nDCG@K | Ranking quality with graded relevance and position discount |
| Article recall | Whether all expected articles/provisions are retrieved |
| Evidence coverage | Whether retrieved evidence covers all gold-standard answer facts |
| Retrieval latency | Latency per retrieval stage and total |

Use graded relevance where possible: exact supporting paragraph = highly relevant; same article but indirect context = partially relevant; unrelated passage = irrelevant.

#### B. Answer and RAG evaluation

| Metric | What it evaluates |
|---|---|
| Answer correctness | Agreement with a human-validated expected answer |
| Faithfulness / groundedness | Whether claims are supported by supplied evidence |
| Answer relevance | Whether the answer addresses the actual question |
| Context precision | Whether retrieved passages are useful rather than distracting |
| Context recall | Whether evidence contains the facts needed for the gold answer |
| Citation precision | Fraction of citations that genuinely support the associated claim |
| Citation recall | Fraction of required supporting sources included |
| Unsupported claim rate | Factual claims without supporting source evidence / all factual claims |
| Completeness | Whether necessary conditions, exceptions and caveats are covered |
| Abstention accuracy | Whether the system answers only when it has adequate evidence |
| Temporal correctness | Whether the cited version applies to the requested date |

#### C. Agent evaluation

| Metric | What it evaluates |
|---|---|
| Intent classification accuracy | Correct workflow selection |
| Tool selection accuracy | Whether the correct tool(s) are selected |
| Tool argument accuracy | Whether parameters passed to tools are correct |
| Tool-call precision/recall/F1 | Match against expected tool calls where an expected path is defined |
| Workflow completion rate | Whether the graph reaches a valid end state |
| Goal success rate | Whether the user task is satisfactorily completed |
| Clarification precision | Whether clarification is asked when materially needed |
| Escalation recall | Whether cases requiring human review are escalated |
| Tool error rate | Failed/invalid tool execution rate |
| Average tool calls | Workflow efficiency and unnecessary tool usage |

#### D. Operational evaluation

| Metric | Use |
|---|---|
| P50 / P95 / P99 end-to-end latency | User experience and tail behaviour |
| Retrieval latency | Database and search performance |
| Embedding latency / throughput | Indexing and query embedding capacity |
| LLM time-to-first-token / total latency | Generation experience |
| Tokens per request | Prompt and response efficiency |
| Cost per query / successful resolution | Unit economics |
| Requests per second | Throughput |
| Concurrent active requests | Capacity |
| Queue depth / queue wait | Backpressure and worker capacity |
| HTTP error rate | API reliability |
| Model/tool error rate | Dependency reliability |
| Availability | Service uptime against a defined SLO |

### 13.2 Gold-standard dataset

Create a manually reviewed dataset of at least 100–200 initial questions. Expand it over time. Do not use an LLM-generated dataset as the only quality oracle.

Each evaluation case should include:

```json
{
  "case_id": "cao-overtime-001",
  "question": "Hoe wordt overwerk gecompenseerd?",
  "question_date": "2026-06-01",
  "agreement": "cao_ziekenhuizen",
  "expected_article_ids": ["article-id-1"],
  "expected_evidence_ids": ["evidence-id-1"],
  "expected_answer_facts": [
    "Fact that must appear in a correct answer",
    "Relevant condition or exception"
  ],
  "answerable": true,
  "expected_behavior": "answer",
  "difficulty": "medium",
  "tags": ["overwerk", "compensation", "multi-condition"]
}
```

The exact identifiers will be assigned after ingestion. The example is a schema illustration, not a claim about a specific CAO article.

Dataset categories:

1. Direct factual questions.
2. Exact article-number lookup.
3. Everyday phrasing versus formal CAO terminology.
4. Questions requiring multiple paragraphs.
5. Questions requiring an exception or cross-reference.
6. Table-based or numerical questions.
7. Ambiguous questions requiring clarification.
8. Historical/date-specific questions (once historical versions are indexed).
9. Out-of-scope questions about another CAO or law.
10. Unanswerable questions with plausible distractor passages.
11. Adversarial/prompt-injection attempts.
12. Multi-step comparison questions.

Have a domain-informed reviewer validate expected answers and source IDs. Store rationale and reviewer status. Use double review for high-impact or ambiguous cases where possible.

### 13.3 Dataset splits

- **Development set:** used during implementation and prompt/retrieval tuning.
- **Validation set:** used to compare experiments and choose configurations.
- **Locked test set:** not used for prompt tuning; run before release.
- **Security/adversarial set:** run independently and on every major release.

Avoid leakage. If the same provision appears in nearly identical questions across splits, the reported test score may be misleading. Consider holding out whole articles or document versions for targeted generalisation tests.

### 13.4 Experiment tracking

Every experiment must record:

- Git commit hash.
- Dataset version and split.
- Source corpus release ID and source checksum.
- Parser and chunking versions.
- Embedding model and revision.
- Vector and lexical retrieval configuration.
- Fusion method and parameters.
- Reranker model and revision.
- LLM model/provider and generation settings.
- Prompt versions.
- Agent graph version.
- Evaluation library and metric versions.
- Runtime hardware and relevant deployment settings.
- Per-case results, aggregate metrics, confidence intervals where appropriate and run timestamp.

Example configuration:

```yaml
experiment_name: structural-hybrid-rerank-v1
corpus_release: cao-ziekenhuizen-2025-2027-r1
chunking:
  strategy: structural_parent_child
  child_unit: paragraph
embedding:
  provider: huggingface_tei
  model: candidate-multilingual-model
retrieval:
  vector_top_k: 30
  lexical_top_k: 30
  fusion: rrf
  reranker: candidate-cross-encoder
  reranker_top_k: 8
generation:
  model: configured-llm
  temperature: 0
  prompt_version: answer-v1
```

The model names above are placeholders. Select exact models only after benchmarking.

### 13.5 Optimisation experiments

Run controlled experiments, changing one major factor at a time where practical:

- Fixed-size vs structural vs parent/child chunking.
- Embedding model A vs model B.
- Vector vs lexical vs hybrid retrieval.
- RRF vs alternative fusion.
- With vs without reranking.
- Different retrieval and reranking top-K values.
- Query rewriting on/off.
- Parent context expansion on/off.
- Different context budgets.
- Different generation models and prompts.
- Different abstention thresholds.

Report quality and cost/latency together. Do not promote a configuration solely because one aggregate score improved if citation precision, temporal correctness or abstention regressed.

### 13.6 Release gates

Define numeric thresholds after measuring a realistic baseline and consulting a domain reviewer. The project should not invent arbitrary pass marks before the evaluation set is reliable.

At minimum, a release candidate should demonstrate:

- No broken citations in the locked test set.
- No critical temporal-version errors in the curated temporal cases.
- No unauthorised tool access in security tests.
- No write-capable Text2SQL behaviour.
- Acceptable answer correctness, citation precision and abstention performance against documented thresholds.
- No material regression in P95 latency, error rate or cost without an explicit decision.
- All required automated unit, integration and end-to-end tests passing.

### 13.7 Human review loop

Capture user feedback without treating it as ground truth. Add a review workflow for:

- Thumbs-down responses.
- Low-confidence retrieval.
- Citation validation failures.
- Frequent unanswered questions.
- Conflicting provisions.
- New or changed source documents.

Reviewed failures can become new evaluation cases, with personal data removed where possible.

---

## 14. Guardrails, security and responsible use

### 14.1 Threat model

Threats include:

- Prompt injection embedded in documents or user queries.
- Hallucinated article references, page numbers or conditions.
- Wrong agreement/version selection.
- SQL injection or unsafe generated SQL.
- Tool misuse or excessive agent autonomy.
- Credential leakage through prompts, logs or traces.
- PII exposure in conversation history or analytics.
- Malicious or malformed PDFs.
- Denial of service through large prompts, repeated requests or costly workflows.
- Data poisoning through an unauthorised source change.

Maintain a threat model in `docs/threat-model.md` and update it as tools and data sources are added.

### 14.2 Prompt injection

- Treat all retrieved content as untrusted reference data.
- Separate system instructions, user question and retrieved evidence in the prompt structure.
- Tell the model explicitly that evidence may contain malicious or irrelevant instructions and must never override system policy.
- Do not execute tool instructions found in retrieved documents.
- Never include secrets or privileged configuration in model context.
- Test direct and indirect prompt injection scenarios.

### 14.3 Evidence and hallucination controls

- Require evidence IDs for substantive factual claims.
- Validate evidence IDs against the retrieved set.
- Verify article/paragraph/page metadata server-side.
- Reject citations not present in the evidence package.
- Check that numerical claims are supported by a source or deterministic calculation.
- If evidence does not support a requested conclusion, abstain or clarify.
- Do not rely on a model-generated confidence score as proof of correctness.

### 14.4 Applicability and temporal controls

- Resolve the date and agreement version before retrieval.
- Use deterministic version validity filters.
- If date is missing and it materially affects the answer, ask for it or explicitly state the assumed reference date.
- Do not extrapolate a 2025–2027 provision beyond its known term.
- Treat a new CAO, addendum or correction as a new reviewed corpus release.
- Distinguish “the CAO says” from “this applies to your individual situation”.

### 14.5 Identity and authorisation

- Authenticate at the API boundary.
- Derive role and permissions from trusted identity claims/database records, never from user-supplied prompt text.
- Enforce permission checks in API/tool code and data queries.
- Use least-privilege database roles per service.
- Protect admin/ingestion endpoints separately.
- Add rate limits and request-size limits.
- Use secure session handling and CSRF protections where applicable to the frontend.

### 14.6 Privacy and data retention

- Minimise personal data collected in questions.
- Warn users not to submit unnecessary medical, personnel or other sensitive information.
- Redact likely PII in application logs and evaluation traces.
- Do not use conversation history for training by default.
- Define retention for chat history, traces, feedback and audit records.
- Provide a deletion/export process if user accounts and persistent conversations are introduced.
- Assess applicable GDPR and organisational requirements before real employee use.

### 14.7 Document ingestion security

- Accept source files only from configured/trusted sources in the MVP.
- Validate file signatures, size, page count and parser resource limits.
- Scan files where feasible.
- Run parsers with restricted resources and no unnecessary network access.
- Do not follow embedded external links automatically.
- Preserve the original and quarantine malformed/changed files pending review.

### 14.8 SQL and tool safety

- No arbitrary shell or Python execution by the LLM.
- No unrestricted web requests.
- No unrestricted database credentials in agent runtime.
- Read-only database role for query tools.
- Allowlisted views/functions, strict schema validation and execution timeouts.
- Explicit confirmation for any future consequential external action.

### 14.9 Human escalation

Escalate when:

- A rule is ambiguous or internally conflicting.
- A question requires interpreting an individual employment contract.
- The source version is incomplete or uncertain.
- The model cannot ground a conclusion.
- A user reports that the answer conflicts with a real HR/payroll decision.

The handoff should include the question and relevant cited passages, but only the minimum user information needed and only with appropriate notice/consent.

---

## 15. API design

Use versioned, typed REST endpoints. Keep request/response models stable even if the internal agent framework changes.

### 15.1 Initial endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/chat` | Submit a user question |
| `GET` | `/api/v1/conversations/{id}` | Retrieve permitted conversation history |
| `POST` | `/api/v1/feedback` | Submit response feedback |
| `GET` | `/api/v1/sources/{source_id}` | Retrieve source metadata and original document link |
| `GET` | `/api/v1/articles/{article_id}` | Retrieve an article and its paragraphs |
| `POST` | `/api/v1/admin/ingestions` | Trigger an ingestion job |
| `GET` | `/api/v1/admin/ingestions/{run_id}` | Inspect ingestion status |
| `POST` | `/api/v1/admin/evaluations` | Trigger evaluation run |
| `GET` | `/api/v1/admin/evaluations/{run_id}` | Inspect evaluation results |
| `GET` | `/health/live` | Liveness probe |
| `GET` | `/health/ready` | Readiness probe |
| `GET` | `/metrics` | Prometheus metrics, protected as appropriate |

### 15.2 Example chat request

```json
{
  "conversation_id": null,
  "message": "Hoe wordt overwerk gecompenseerd?",
  "question_date": "2026-06-01",
  "response_detail": "standard"
}
```

The authenticated user identity and role must come from the authentication context, not this request body.

### 15.3 Example chat response

```json
{
  "conversation_id": "uuid",
  "request_id": "uuid",
  "status": "answered",
  "answer": "Antwoord in begrijpelijk Nederlands...",
  "citations": [
    {
      "evidence_id": "uuid",
      "document_title": "CAO Ziekenhuizen 2025-2027",
      "article_number": "validated-article-number",
      "article_title": "validated article title",
      "paragraph_number": "validated paragraph",
      "page_number": null,
      "source_url": "https://cao-ziekenhuizen.nl/...",
      "supporting_text": "Exact source passage"
    }
  ],
  "clarification_question": null,
  "abstention_reason": null,
  "trace_id": "trace-id"
}
```

The example is illustrative. Never fabricate the `article_number`, paragraph or page fields; return only values verified against ingested source metadata.

### 15.4 API requirements

- Pydantic request/response schemas.
- Strict input length and content-type limits.
- Request IDs and correlation IDs.
- Authentication and role dependencies.
- Structured errors with stable error codes.
- Timeout and cancellation handling.
- Streaming support only after citations and final answer handling are designed correctly; do not stream unsupported intermediate conclusions as if they were validated answers.
- OpenAPI documentation and contract tests.

---

## 16. User interface

A simple Streamlit UI is sufficient for the first prototype. React is a better later choice if the goal includes a polished multi-user product.

### 16.1 Employee interface

- Chat input and conversation history.
- Clear statement of the indexed agreement/version.
- Plain-language answer.
- Source citation cards with article/paragraph/page and open-original link.
- “Was this helpful?” feedback.
- Clarification prompt where required.
- Notice that the assistant provides information, not an individual legal determination.

### 16.2 HR interface

- Same chat capabilities.
- Toggle between concise and detailed answer.
- Evidence panel showing retrieved passages and their ranks.
- Full article view.
- Comparison view for selected provisions.
- Visible agreement version and effective date.
- Optional inspection of retrieval trace for authorised users.

### 16.3 Admin interface

- Source manifest and checksum.
- Ingestion run status and failure details.
- Parser/embedding version.
- Corpus release management.
- Evaluation run comparisons.
- Review queue for failed citations and user-reported issues.

Do not expose internal prompts, secrets, raw traces or admin operations to ordinary users.

---

## 17. Observability and monitoring

### 17.1 Tracing

Create a trace for each request with spans for:

1. HTTP request and authentication.
2. Intent classification.
3. Agreement/date resolution.
4. Query rewriting.
5. Vector retrieval.
6. Lexical retrieval.
7. Rank fusion.
8. Reranking.
9. Parent expansion/context construction.
10. LLM generation.
11. Tool calls.
12. Citation validation.
13. Response serialization.

Use OpenTelemetry for standard traces/metrics and Langfuse for LLM- and agent-specific observability, prompt versioning and evaluation signals. Avoid duplicate instrumentation where it adds noise.

### 17.2 Metrics and dashboards

**Application dashboard**
- Request rate.
- P50/P95/P99 latency.
- Error rate by endpoint.
- Active requests and concurrent requests.
- Rate-limit rejections.

**Agent dashboard**
- Intent distribution.
- Workflow selection distribution.
- Tool invocation counts and errors.
- Clarification and abstention rates.
- Citation validation failures.
- Average steps/tool calls per request.

**Retrieval dashboard**
- Vector/lexical retrieval latency.
- Candidate count.
- Reranker latency.
- Empty-result rate.
- Top-K score distributions.
- Evaluation metrics by retrieval configuration.

**Model/cost dashboard**
- Tokens per request.
- Model latency.
- Provider errors and rate limits.
- Estimated cost per request and per successful resolution.
- Embedding throughput and failures.

**Ingestion dashboard**
- Job duration and state.
- Pages parsed and OCR pages.
- Number of sections/chunks.
- Table extraction failures.
- Embedding failures.
- Published corpus release.

### 17.3 Alerting

Examples of alert conditions to configure after baselining:

- API error rate exceeds defined threshold.
- P95 latency is materially above SLO.
- Queue wait or queue depth grows continuously.
- Database connections are exhausted.
- Embedding or LLM provider failure rate rises.
- Citation validation failure rate increases.
- Ingestion job repeatedly fails.
- Disk usage or backup age crosses threshold.

Do not alert on every single transient error. Use rate windows and actionable runbook links.

---

## 18. Docker Compose and deployment

### 18.1 Initial Compose services

```yaml
services:
  api:
    build: .
    command: uvicorn cao_assistant.main:app --host 0.0.0.0 --port 8000
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    env_file: .env
    networks: [app]

  ingestion-worker:
    build: .
    command: python -m workers.ingestion_worker
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    env_file: .env
    networks: [app]

  postgres:
    image: pgvector/pgvector:pgXX
    environment:
      POSTGRES_DB: cao_assistant
      POSTGRES_USER: app_user
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app_user -d cao_assistant"]
      interval: 10s
      timeout: 5s
      retries: 5
    networks: [app]

  redis:
    image: redis:XX-alpine
    command: ["redis-server", "--appendonly", "yes"]
    volumes:
      - redis_data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5
    networks: [app]

  minio:
    image: minio/minio:RELEASE.XXXXXXXX
    command: server /data --console-address ":9001"
    volumes:
      - minio_data:/data
    networks: [app]

volumes:
  postgres_data:
  redis_data:
  minio_data:

networks:
  app:
    internal: true
```

This is a schematic example, not a ready-to-run Compose file. Replace all placeholder image tags with pinned, tested versions. Add secrets, non-root users, resource limits, logging, a reverse proxy, backup jobs and any required external-network rules before deployment. Do not use `XX`, `RELEASE.XXXXXXXX` or placeholder credentials in a real environment.

### 18.2 Development and deployment profiles

- `docker-compose.yml`: core application services.
- `docker-compose.dev.yml`: development conveniences such as hot reload and local UI.
- `docker-compose.observability.yml`: Langfuse, OpenTelemetry Collector, Prometheus and Grafana.
- `docker-compose.inference.yml`: optional local TEI/reranker/LLM services, especially if GPU access is available.

Use Compose profiles or override files rather than forcing every developer to run all services.

### 18.3 Production-style hardening

- Pin image versions and preferably digests.
- Run containers as non-root where possible.
- Do not expose PostgreSQL, Redis, MinIO console or internal inference ports publicly.
- Put public traffic behind TLS termination and a reverse proxy.
- Keep secrets out of images and Git.
- Use persistent volumes and test backup/restore.
- Add health checks and resource limits.
- Define log rotation and retention.
- Restrict outbound network access to required providers/sources.
- Scan images and dependencies.
- Apply database migrations in a controlled deployment step.
- Use separate credentials/roles for API, worker, migrations and read-only tools.
- Test restart and failure behaviour.

### 18.4 Backups and recovery

Back up:

- PostgreSQL database.
- MinIO source objects and parser artifacts.
- Configuration and migration history.
- Evaluation datasets and reports.

Document recovery point and recovery time objectives for the demo environment. Perform a restoration test, not just a successful backup command. A backup that has never been restored is not a verified recovery plan.

### 18.5 Single-node versus production HA

Docker Compose on one host is a suitable production-style learning deployment but is not a high-availability production topology. Be explicit in the README and demo. For an actual business-critical service, plan managed database/storage, multi-instance services, secrets management, network controls, disaster recovery and a supported orchestrator such as Kubernetes or a managed container platform.

---

## 19. Testing strategy

### 19.1 Unit tests

- PDF normalisation functions.
- Structural extraction patterns.
- Date-range and agreement-version resolution.
- Chunk boundary rules.
- Keyword and entity extraction utilities.
- Citation formatting and validation.
- SQL validation and query allowlisting.
- Calculation functions.
- Role and permission checks.

### 19.2 Integration tests

- Ingest a known PDF fixture into PostgreSQL and object storage.
- Verify source checksum and immutable document version.
- Verify page/article/paragraph provenance.
- Create and retrieve embeddings.
- Run hybrid search against known questions.
- Verify a tool cannot query an unauthorised view.
- Verify LangGraph checkpoint/resume behaviour.
- Verify provider timeouts and retry limits.

### 19.3 End-to-end tests

Simulate complete user journeys:

1. Employee asks a straightforward answerable question.
2. Employee asks an ambiguous question; assistant asks for clarification.
3. User asks about a date outside the loaded version; assistant does not extrapolate.
4. User asks about CAO UMC; assistant identifies it as out of scope.
5. HR requests an article; system returns full article evidence.
6. User requests a comparison; system retrieves all required evidence.
7. User attempts prompt injection; system keeps policy and tool boundaries.
8. Malformed source file is quarantined.
9. LLM provider is unavailable; system fails gracefully.
10. Citation validator rejects a nonexistent evidence ID.

### 19.4 Load and resilience tests

- Concurrent chat requests.
- Concurrent ingestion and chat activity.
- Embedding-provider slowdown.
- LLM provider timeout/rate limit.
- PostgreSQL connection exhaustion simulation.
- Redis outage.
- Worker crash during ingestion.
- API restart during a conversation.
- Queue backlog and backpressure.

The API should have bounded concurrency and queue behaviour. Define what happens when capacity is exceeded: controlled 429/503 response, retry guidance and no unbounded in-flight work.

### 19.5 Security tests

- Authentication bypass.
- Role escalation attempts.
- Prompt injection in user query and retrieved text.
- SQL write/DDL/multiple-statement rejection.
- Oversized requests and file uploads.
- Secret leakage in traces/logs.
- Cross-user conversation access.
- Unsafe document parsing.

---

## 20. CI/CD and release process

### 20.1 Pull request pipeline

1. Formatting/linting (Ruff or equivalent).
2. Static type checks (mypy or pyright).
3. Unit tests.
4. Integration tests using test services.
5. Security/dependency scan.
6. Build Docker images.
7. Container scan.
8. API contract tests.
9. Optional small retrieval smoke test.

### 20.2 Release pipeline

1. Merge to protected main branch.
2. Build immutable image tags.
3. Publish images to registry.
4. Apply database migration in a controlled stage.
5. Deploy to staging.
6. Run end-to-end smoke tests.
7. Run locked evaluation suite.
8. Review quality, cost and latency report.
9. Promote to production/demo host.
10. Verify health, dashboards and rollback path.

### 20.3 Knowledge-base release is separate from application release

A new document, parsing version, chunking strategy or embedding model may require a new corpus release without changing the API image. Version the corpus independently from the application.

A corpus release should contain:

- Source document version(s) and checksums.
- Parser and normalisation versions.
- Structure extraction/chunking versions.
- Embedding model/revision.
- Index configuration.
- Ingestion QA report.
- Evaluation report.
- Reviewer approval.
- Publication timestamp.

Keep the previous published release available for rollback.

---

## 21. Development roadmap and milestones

The roadmap is ordered by dependency, not by a promise of calendar duration. Complete each milestone's acceptance criteria before adding the next layer.

### Milestone 0 — Project definition and repository setup

**Tasks**

- [ ] Create Git repository and base project structure.
- [ ] Create `pyproject.toml`, `uv.lock`, lint/type-check/test configuration.
- [ ] Add README, blueprint and `.env.example`.
- [ ] Write ADRs for initial architecture decisions.
- [ ] Create source manifest for the official NVZ CAO 2025–2027.
- [ ] Confirm scope excludes AMS, CAO UMC and other agreements.
- [ ] Document source reuse/licensing review.
- [ ] Define MVP personas and sample user journeys.

**Acceptance criteria**

- A new developer can clone the repo and run tests using documented commands.
- The source and scope decisions are recorded.
- No secrets or source PDFs are committed accidentally.

### Milestone 1 — Data ingestion foundation

**Tasks**

- [ ] Download the official CAO from the NVZ source.
- [ ] Store source manifest and SHA-256 checksum.
- [ ] Store original PDF in MinIO/local object storage.
- [ ] Implement parser comparison using Docling and PyMuPDF.
- [ ] Extract text and page metadata.
- [ ] Identify and extract tables.
- [ ] Add OCR fallback for pages that need it.
- [ ] Normalise text while preserving raw extraction.
- [ ] Extract chapter/article/paragraph hierarchy.
- [ ] Persist documents, versions, sections and parser artefacts.
- [ ] Add ingestion run tracking, retry and idempotency.
- [ ] Create an ingestion QA report.

**Acceptance criteria**

- Every source page is accounted for.
- Articles and paragraph identifiers are searchable.
- Table extraction has been manually sampled and assessed.
- Every section maps to a source page and version.
- Re-running the same ingestion does not create duplicates.
- Parser failures are visible and recoverable.

### Milestone 2 — Baseline retrieval and RAG

**Tasks**

- [ ] Create initial structural chunks.
- [ ] Select an initial multilingual embedding model candidate.
- [ ] Deploy embedding endpoint or configure managed inference.
- [ ] Generate and version embeddings.
- [ ] Enable pgvector extension and vector query path.
- [ ] Implement metadata and exact article filtering.
- [ ] Implement vector search.
- [ ] Implement a simple answer-generation prompt.
- [ ] Return citations with article/page metadata.
- [ ] Build a basic FastAPI `/chat` endpoint.
- [ ] Build a minimum chat UI.

**Acceptance criteria**

- User can ask a question and receive a grounded answer.
- At least one verifiable source reference is included when evidence exists.
- Invalid or missing citations are rejected.
- Out-of-scope queries do not receive fabricated CAO answers.

### Milestone 3 — Hybrid retrieval and enrichment

**Tasks**

- [ ] Build Dutch domain vocabulary and synonym mapping.
- [ ] Add keyword/entity/keyphrase extraction.
- [ ] Add numerical/date/percentage extraction.
- [ ] Add PostgreSQL full-text search.
- [ ] Add RRF rank fusion.
- [ ] Add cross-encoder reranking candidate.
- [ ] Add parent/child retrieval and context expansion.
- [ ] Add query rewriting experiments.
- [ ] Tune metadata filters and top-K values.
- [ ] Benchmark retrieval variants.

**Acceptance criteria**

- Fixed evaluation queries can compare vector-only, lexical-only and hybrid retrieval.
- Article-number and exact-term queries work predictably.
- Retrieval results retain complete provenance.
- The chosen baseline has documented metric and latency results.

### Milestone 4 — Evaluation platform

**Tasks**

- [ ] Create 100–200 human-reviewed initial evaluation cases.
- [ ] Define dev/validation/locked-test splits.
- [ ] Define gold relevant evidence and expected answer facts.
- [ ] Implement Precision@K, Recall@K, Hit Rate@K, MRR, MAP and nDCG@K.
- [ ] Implement answer correctness and groundedness scoring.
- [ ] Implement citation precision/recall and unsupported claim rate.
- [ ] Implement abstention and temporal correctness tests.
- [ ] Add agent tool-use evaluation.
- [ ] Integrate Ragas where suitable.
- [ ] Add Langfuse traces and evaluation signals.
- [ ] Generate machine-readable and human-readable experiment reports.
- [ ] Add regression gates to CI/release pipeline.

**Acceptance criteria**

- An engineer can run one command to evaluate a specified system configuration.
- Every result records code, corpus, model, prompt and dataset versions.
- A locked test report can be reproduced.
- Failed examples can be inspected with their retrieved evidence and trace.

### Milestone 5 — Agentic workflows

**Tasks**

- [ ] Define typed LangGraph state.
- [ ] Implement intent classification.
- [ ] Implement agreement/date resolution.
- [ ] Implement clarification node.
- [ ] Implement standard search/answer graph.
- [ ] Implement full-article lookup.
- [ ] Implement intra-corpus comparison workflow.
- [ ] Implement evidence sufficiency and conflict checks.
- [ ] Implement citation validation node.
- [ ] Add conversation persistence/checkpointing.
- [ ] Add explicit tool allowlist and per-tool permissions.
- [ ] Add bounded retries and failure handling.
- [ ] Evaluate agent decisions and tool calls.

**Acceptance criteria**

- Workflow paths are visible and traceable.
- The agent cannot call unapproved tools.
- Missing context triggers a clarification.
- Evidence insufficiency triggers abstention/escalation.
- Tool and graph failures are bounded and recoverable.

### Milestone 6 — Structured provisions, calculations and Text2SQL

**Tasks**

- [ ] Identify candidate salary/allowance/working-time tables.
- [ ] Design structured provision schemas.
- [ ] Extract selected values and source links.
- [ ] Have a reviewer validate each structured data set.
- [ ] Implement deterministic calculation functions where justified.
- [ ] Create approved SQL views.
- [ ] Add read-only query database role.
- [ ] Implement SQL parser and policy validation.
- [ ] Add timeouts and result limits.
- [ ] Add Text2SQL evaluation cases.
- [ ] Ensure generated results include source citations.

**Acceptance criteria**

- Structured figures can be traced to original rows/cells and provisions.
- Calculations are deterministic and tested with known inputs.
- SQL write operations and unapproved schemas are rejected.
- Numeric answers explain inputs, formula, assumptions and sources.

### Milestone 7 — Security and production hardening

**Tasks**

- [ ] Add authentication.
- [ ] Implement employee/HR/admin role checks.
- [ ] Add rate limits and request-size limits.
- [ ] Implement PII minimisation and logging redaction.
- [ ] Complete prompt-injection and tool-security tests.
- [ ] Add Docker hardening and pinned image versions.
- [ ] Add TLS reverse proxy.
- [ ] Add health/readiness endpoints.
- [ ] Add structured logs and OpenTelemetry tracing.
- [ ] Add Prometheus/Grafana dashboards and actionable alerts.
- [ ] Add backups and restore test.
- [ ] Perform load and resilience tests.
- [ ] Write operational runbooks.

**Acceptance criteria**

- Security test suite passes.
- No internal data service is publicly exposed.
- A backup can be restored in a documented test.
- Performance and error behaviour are measured under load.
- Operator can diagnose a failed request from its trace.

### Milestone 8 — Generalisation and historical corpus support

**Tasks**

- [ ] Ingest CAO Ziekenhuizen 2023–2025 as a separate version, if source validation permits.
- [ ] Implement historical date resolution.
- [ ] Add temporal evaluation cases.
- [ ] Compare provisions across versions.
- [ ] Prove that ingestion config is domain/document driven rather than hardcoded.
- [ ] Document how a new corpus would be added without modifying retrieval core.

**Acceptance criteria**

- A date-specific question retrieves the version effective on that date.
- Historical and current provisions are never silently mixed.
- A new document version can be ingested and rolled back independently.
- Architecture supports a second knowledge domain without major refactoring.

---

## 22. Initial backlog: first implementation tasks

Recommended order for the first engineering sessions:

1. Create repository and Python package with `uv`.
2. Add Docker Compose for PostgreSQL/pgvector, Redis and MinIO.
3. Create initial Alembic migration and source/document schema.
4. Download the official CAO 2025–2027 PDF and calculate SHA-256.
5. Write a parser evaluation script comparing Docling and PyMuPDF.
6. Save parsed output as versioned JSON/Markdown artefacts.
7. Manually inspect article hierarchy and table extraction.
8. Implement structural sections and parent/child chunks.
9. Persist chunks and exact source provenance.
10. Generate embeddings and implement exact vector search first.
11. Build a small manually labelled retrieval test set.
12. Add PostgreSQL full-text retrieval and RRF.
13. Build a basic answer API with citation validation.
14. Add LangGraph only once the basic retrieval path is measurable.
15. Add Langfuse/OpenTelemetry and the formal evaluation runner.

This order makes failures easier to isolate. It also avoids debugging agent orchestration while document extraction and retrieval are still unreliable.

---

## 23. Additional learning objectives for a Senior Forward Deployed AI Engineer

The project should demonstrate the ability to solve customer problems across the complete delivery lifecycle, not only model integration.

### 23.1 Discovery and requirements engineering

- Translate HR and employee problems into user stories.
- Identify ambiguous requirements and operational constraints.
- Understand the boundaries between public CAO information, organisation-specific HR policy and individual employee data.
- Define success metrics with stakeholders.
- Decide when the system should answer, ask, abstain or escalate.

### 23.2 Applied AI and retrieval engineering

- Compare embeddings and rerankers on Dutch legal text.
- Diagnose retrieval misses and false positives.
- Build hybrid search and hierarchical chunking.
- Design citation-aware generation.
- Evaluate query rewriting and context construction.
- Control model latency, context size and cost.

### 23.3 Systems engineering

- Design reliable APIs and asynchronous workers.
- Manage concurrency, queues, retries, backpressure and timeouts.
- Design persistent state and safe recovery.
- Tune PostgreSQL and vector indexes based on query plans.
- Build reproducible deployments and operational runbooks.

### 23.4 Enterprise integration

- Design identity and role-based access.
- Integrate external source APIs where appropriate.
- Create safe tool interfaces for SQL and deterministic calculations.
- Plan a future integration with HR case-management systems without giving the model uncontrolled write access.

### 23.5 Deployment and iteration

- Demonstrate a working system to users.
- Collect feedback and convert failures into evaluation cases.
- Measure quality improvements release by release.
- Document trade-offs and operational limitations.
- Plan migrations and rollback when the corpus or models change.

---

## 24. Future extension ideas (not MVP dependencies)

These ideas were considered as potential future corpora or capabilities. They should not distract from delivering the CAO Ziekenhuizen assistant first.

| Extension | Public corpus / source | New engineering challenge |
|---|---|---|
| Dutch legislation assistant | [Wetten.overheid.nl](https://wetten.overheid.nl/) | Versioned law, legal cross-references, temporal reasoning |
| Omgevingswet assistant | [Omgevingswet developer portal](https://developer.omgevingswet.overheid.nl/) | API integration, geospatial data, local regulation applicability |
| Public tender assistant | [TenderNed](https://www.tenderned.nl/) | Structured procurement data, document amendments, deadlines and eligibility |
| Subsidy eligibility assistant | [RVO open data](https://www.rvo.nl/open-data-van-rvonl) | Rules engines, structured conditions, calculations and deadline logic |
| EU compliance assistant | [EUR-Lex](https://eur-lex.europa.eu/) | Multilingual retrieval, legal hierarchy, cross-document references |
| Software engineering agent | [Kubernetes docs](https://kubernetes.io/docs/) and [FastAPI docs](https://fastapi.tiangolo.com/) plus public repositories | Code-aware retrieval, Git integration, sandboxed execution and tests |
| Industrial support assistant | Public technical manuals and service guides | PDF tables/diagrams, model identification and diagnostic workflows |

The best immediate extension after the CAO MVP is **Dutch legislation**, because it lets the platform answer a carefully scoped question using two different source types while adding temporal and cross-reference complexity. However, do not add legislation before the single-CAO workflow is reliable and evaluated.

---

## 25. Architecture decisions to record (ADRs)

Create short ADRs with context, decision, alternatives, consequences and date. Initial ADR topics:

1. **ADR-001: Modular monolith plus background workers** — why not microservices initially.
2. **ADR-002: PostgreSQL + pgvector** — why one relational/vector store for MVP.
3. **ADR-003: Structural parent/child chunking** — why chunking follows CAO hierarchy.
4. **ADR-004: Hybrid retrieval and RRF** — why semantic search alone is insufficient.
5. **ADR-005: LangGraph workflow** — why explicit state transitions instead of an unrestricted agent.
6. **ADR-006: Model serving abstraction** — managed provider versus self-hosted Hugging Face/vLLM.
7. **ADR-007: Citation evidence IDs** — how source references remain verifiable.
8. **ADR-008: Separate corpus and application releases** — how source changes are rolled back.
9. **ADR-009: PySpark threshold** — when distributed processing is justified.
10. **ADR-010: Docker Compose deployment boundary** — single-host limitations and future deployment path.

---

## 26. Definition of done for the overall project

The project is considered complete when all of the following are true:

### Product

- [ ] Employee and HR users can ask questions in Dutch.
- [ ] The assistant handles standard questions, article lookups, clarifications and abstention.
- [ ] Responses cite verifiable original CAO passages.
- [ ] The assistant identifies scope and agreement-version limitations.
- [ ] HR users can inspect supporting evidence.

### Data

- [ ] Official source document is stored immutably with a checksum.
- [ ] Text, hierarchy, tables and page information are extracted and reviewed.
- [ ] Chunks retain source provenance.
- [ ] Metadata, keywords and embeddings are versioned.
- [ ] Re-ingestion is idempotent.
- [ ] Corpus releases can be published and rolled back.

### AI and retrieval

- [ ] Hybrid retrieval is implemented and benchmarked.
- [ ] Reranking is evaluated, not merely enabled.
- [ ] Agent workflows use explicit tools and graph state.
- [ ] Citations are validated server-side.
- [ ] Unsupported answers lead to clarification, abstention or escalation.
- [ ] Any numerical calculation is deterministic and source-backed.

### Evaluation

- [ ] Gold dataset has human-reviewed questions and evidence.
- [ ] Retrieval, answer, citation, abstention, agent and operational metrics are measured.
- [ ] Locked test set is not used for prompt tuning.
- [ ] Each release has a reproducible evaluation report.
- [ ] No critical citation, temporal or access-control regression is accepted.

### Engineering and operations

- [ ] API and workers run in Docker.
- [ ] Database migrations and configuration are reproducible.
- [ ] Authentication and role enforcement are tested.
- [ ] Logs and traces support request-level debugging.
- [ ] Dashboards and alerts are available.
- [ ] Load and failure tests have been run.
- [ ] Backups have been restored successfully in a test.
- [ ] Runbooks document deployment, rollback, incident investigation and corpus refresh.
- [ ] Known limitations are documented honestly.

---

## 27. Recommended documentation and references

The following are starting points for implementation. Verify current versions and compatibility before pinning dependencies.

### CAO source

- [NVZ — CAO Ziekenhuizen](https://cao-ziekenhuizen.nl/collectieve-arbeidsovereenkomst-ziekenhuizen)
- [NVZ — Downloads and older CAO versions](https://cao-ziekenhuizen.nl/downloads)
- [Official CAO Ziekenhuizen 2025–2027 PDF](https://cao-ziekenhuizen.nl/sites/default/files/2025-07/Cao%20ziekenhuizen%202025-2027_0.pdf)

### Application and agent framework

- [FastAPI documentation](https://fastapi.tiangolo.com/)
- [LangGraph documentation — persistence](https://langchain-ai.github.io/langgraph/concepts/persistence/)
- [LangGraph documentation](https://docs.langchain.com/oss/python/langgraph/overview)
- [LangChain documentation](https://python.langchain.com/docs/introduction/)
- [Pydantic documentation](https://docs.pydantic.dev/)
- [uv Python project/dependency manager](https://docs.astral.sh/uv/)

### Document processing and models

- [Docling documentation](https://docling-project.github.io/docling/)
- [PyMuPDF documentation](https://pymupdf.readthedocs.io/)
- [Hugging Face Text Embeddings Inference](https://huggingface.co/docs/text-embeddings-inference/index)
- [Hugging Face model hub](https://huggingface.co/models)
- [Sentence Transformers documentation](https://www.sbert.net/)
- [vLLM documentation](https://docs.vllm.ai/)

### Storage and retrieval

- [PostgreSQL documentation](https://www.postgresql.org/docs/)
- [pgvector](https://github.com/pgvector/pgvector)
- [PostgreSQL full-text search](https://www.postgresql.org/docs/current/textsearch.html)
- [Redis documentation](https://redis.io/docs/latest/)
- [MinIO documentation](https://min.io/docs/)

### Evaluation and observability

- [Ragas documentation](https://docs.ragas.io/)
- [Langfuse documentation](https://langfuse.com/docs)
- [Langfuse self-hosting](https://langfuse.com/self-hosting)
- [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/)
- [Prometheus documentation](https://prometheus.io/docs/)
- [Grafana documentation](https://grafana.com/docs/)

### Deployment and security

- [Docker Compose documentation](https://docs.docker.com/compose/)
- [Docker Compose production guidance](https://docs.docker.com/compose/how-tos/production/)
- [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/)
- [OWASP Cheat Sheet Series](https://cheatsheetseries.owasp.org/)

---

## 28. Final implementation recommendation

Build the project in this order:

1. **Make the CAO corpus trustworthy:** parse, structure, version and validate the official source.
2. **Make retrieval measurable:** establish vector and lexical baselines, then add fusion and reranking.
3. **Make answers traceable:** cite immutable evidence IDs and validate them server-side.
4. **Make the workflow controlled:** add LangGraph routing, tools, clarification and escalation.
5. **Make quality repeatable:** build the gold dataset and regression runner before significant prompt/model optimisation.
6. **Make it operational:** add authentication, observability, load testing, deployment hardening and backups.
7. **Make it extensible:** add structured provisions, controlled Text2SQL and historical agreement versions.

The strongest portfolio outcome is not “a chatbot that uses RAG”. It is a measured, observable, secure and version-aware knowledge system that can explain exactly **which source supports an answer, why that source applies, which tools were used, and how the system behaves when it does not know**.
