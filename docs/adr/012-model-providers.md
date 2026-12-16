# ADR-012: Local embeddings, Anthropic Claude for answers

**Status:** Accepted (Phase 2). The LLM choice is provisional until Bouke confirms it.

## Context
Phase 2 needs an embedding model (Dutch text, ~900 chunks per domain now, more later) and an
LLM that writes grounded Dutch answers with citations. Both sit behind protocols
(`Embedder`, `LLMClient`) and plugin registries, chosen in settings (`KP_EMBEDDER`, `KP_LLM`).

## Decision
**Embeddings: `intfloat/multilingual-e5-base`, run locally** with sentence-transformers
(plugin `sentence_transformers`). 768 dimensions, good Dutch retrieval, free, and no document
text leaves the machine for indexing. CPU-only PyTorch is pinned through uv (also in the
Docker image, which would otherwise pull several GB of CUDA libraries). Embedding the whole
CAO takes about 2 minutes on CPU. Vectors are stored per model name in `chunk_embeddings`,
so a model switch is `kp embed` again, side by side with the old vectors.

A `hashing` embedder (bag of words) exists only for tests and offline smoke runs.

**LLM: Anthropic Claude (`claude-opus-5-5`, effort `medium`)** through the official SDK
(plugin `anthropic`). It uses structured outputs (a JSON schema for status, answer, cited
passages), and the server-side fallback beta, so a safety decline is retried on another
model instead of failing the turn. A refusal or truncated answer becomes `LLMError`, which
the API maps to a controlled `503 llm_unavailable`, as it does for a missing key or outage.

## Consequences
- Needs `KP_ANTHROPIC_API_KEY`. Without it everything except answer generation works, and the
  chat answers with a clear error. A fully local option (e.g. an Ollama plugin) can be added
  behind the same protocol if data may not leave the machine.
- Question text and retrieved passages are sent to Anthropic for each answer.
- E5 similarity scores are compressed (0.8 to 0.9 for most text), so the
  `KP_MIN_EVIDENCE_SCORE` threshold only catches clearly unrelated questions. Out-of-scope
  questions with related wording are handled by the prompt's scope rules and the citation
  validator, not by the score.
