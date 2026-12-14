# Scope (MVP)

Summarises the decisions from blueprint §2-3 that are binding for the build. The domain-specific
parts (sources, in/out of scope) are also machine-readable in
[`domains/cao_ziekenhuizen/domain.yaml`](../domains/cao_ziekenhuizen/domain.yaml).

## In scope
- **Corpus:** one document, CAO Ziekenhuizen 2025-2027 (valid 1 Feb 2025 to 31 Jan 2027,
  inclusive), from the official NVZ source.
- **Content:** text, structure (chapters, articles, paragraphs), tables and source metadata.
- **Language:** Dutch questions and answers.
- **Users:** employee-style and HR-style profiles (roles `employee`, `hr`, `admin`).
- **Answers:** grounded in retrieved evidence, with citations verified against ingested
  metadata; clarification and abstention when evidence is insufficient.
- **Temporal logic:** pick the agreement version valid on the question date; never assume a
  future version.

## Out of scope (first release)
- CAO UMC, AMS (Arbeidsvoorwaarden Medisch Specialisten), CAO VVT, Gehandicaptenzorg and other
  agreements. They are never mixed into this corpus; each would be its own domain pack.
- Older CAO versions in the live corpus (added as separate versions in Phase 8).
- Individual contracts, personnel files, payroll, confidential HR policies.
- Individual legal advice or binding decisions about someone's entitlements.
- Autonomous browsing, arbitrary code/SQL execution, fine-tuning, Spark, Kubernetes.

## Sources and licensing
| Source | Use | Notes |
|---|---|---|
| NVZ, <https://cao-ziekenhuizen.nl/downloads> | Canonical CAO PDF | Exact PDF URL, retrieval date and SHA-256 are pinned in Phase 1 |

- Public availability is **not** a redistribution licence. The PDF is stored locally / in the
  blob store, never committed (`.gitignore`), never republished.
- Every citation keeps attribution to the source and version.
- Gold evaluation questions (Phase 3) quote only short passages needed for testing.
- Before each corpus refresh: follow the checklist in blueprint §2.3 (replacement/addendum
  check, checksum, effective dates, no negotiation results or AMS documents by mistake,
  reviewer sign-off).

## Personas and sample journeys

**Employee** wants short, plain answers.
1. Asks "Hoeveel vakantie-uren bouw ik op?" → gets the rule in plain Dutch, cited to article and
   paragraph, plus the disclaimer.
2. Asks about overtime on a public holiday without saying when → is asked one clarifying
   question (the date / work pattern) only if it changes the answer.

**HR professional** wants evidence.
1. Asks "Vat artikel X samen, inclusief de uitzonderingen" → gets a summary that separates rule,
   exceptions and cross-references, with an evidence panel showing the source passages.
2. Compares two provisions → gets a side-by-side with citations for each claim.

**Curator / admin** manages the corpus.
1. Adds a new CAO version: updates the source manifest, ingests, reviews the QA report,
   runs evals, publishes a corpus release (and can roll back).
