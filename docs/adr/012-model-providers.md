# ADR-012: Local embeddings and a local open-weight LLM

**Status:** Accepted (Phase 2; LLM part revised on 2026-12-16 at Bouke's request: run
locally with a free open-weight model instead of a hosted API)

## Context
Phase 2 needs an embedding model (Dutch text, ~900 chunks per domain now, more later) and an
LLM that writes grounded Dutch answers with citations. Both sit behind protocols
(`Embedder`, `LLMClient`) and plugin registries, chosen in settings (`KP_EMBEDDER`, `KP_LLM`).
Requirement: free, open weights from Hugging Face, downloaded once and run on this machine
(RTX 4070 Ti, 12 GB VRAM; 31 GB RAM).

## Decision
**Embeddings: `intfloat/multilingual-e5-base`, run locally** with sentence-transformers
(plugin `sentence_transformers`). 768 dimensions, good Dutch retrieval. CPU-only PyTorch is
pinned through uv (also in the Docker image, which would otherwise pull several GB of CUDA
libraries). Embedding the whole CAO takes about 2 minutes on CPU. Vectors are stored per model
name in `chunk_embeddings`, so a model switch is `kp embed` again, side by side.
A `hashing` embedder (bag of words) exists only for tests and offline smoke runs.

**LLM: Google Gemma 4 12B instruct, Google's own quantisation-aware 4-bit GGUF
(`google/gemma-4-12B-it-qat-q4_0-gguf`, 7 GB), served by llama.cpp** (`llama-server`, CUDA
Docker image pinned by digest) as the compose service `llm`. The app talks to it through the
OpenAI-compatible chat completions API (plugin `openai_compatible`, now the default), with the
answer constrained to our JSON schema by llama.cpp's grammar support.

Why Gemma 4 (review of December 2026):
- **License:** Apache 2.0, no gating, free for commercial use. (Llama 4 is too large for one
  12 GB GPU, and its community licence is more restrictive.)
- **Dutch:** on the EuroEval Dutch leaderboard (September 2026) the Gemma 4 and Qwen 3.6
  families are the best open-weight models; gemma-4-31B-it scored highest of the open models
  on Dutch sentiment and local knowledge.
- **Fits the GPU:** the newest Qwen (3.6) comes only in 27B and 35B-A3B sizes, which need
  CPU offloading here. Gemma 4 12B at 4 bits runs fully on the GPU: about 48 tokens/s,
  most answers in 3 to 10 seconds. Google's model card: MMLU-Pro 77.2, multilingual MMLU
  83.4 for the 12B (26B-A4B: 82.6 / 86.3; 31B: 85.2 / 88.4).
- **Upgrade path:** `KP_LLM_HF_MODEL` in `.env` picks another GGUF (e.g. the 26B-A4B MoE
  with partial CPU offload) without code changes. Phase 3 evaluation decides if it is worth it.

Reasoning ("thinking") is off by default (`KP_LLM_THINKING=false`): with it, answers take
about 20 s instead of 3. Phase 3 measures whether it improves quality.

The `anthropic` plugin (Claude via the official SDK) stays available as an option
(`KP_LLM=anthropic`, `KP_LLM_MODEL`, `KP_ANTHROPIC_API_KEY`).

**Weights on the host, not in a Docker volume:** `kp download-llm` downloads the GGUF named
by `KP_LLM_GGUF_REPO` / `KP_LLM_GGUF_FILE` once into `data/models/llm/`, and compose mounts
that folder read-only into the `llm` container. The download is a repeatable command, the
file survives `docker compose down -v`, and the same file works with a native `llama-server`.

## Consequences
- No document text or question leaves the machine; no API costs.
- Needs an NVIDIA GPU with Docker GPU support for usable speed (CPU-only works, slowly).
- A 12B model follows the citation format less strictly than frontier models (it sometimes
  writes "[Artikel 7.4.1 lid 1]" next to the required labels); the server-side validator
  accepts only labels from the evidence package, so this costs formatting, not correctness.
- E5 similarity scores are compressed (0.8 to 0.9 for most text), so the
  `KP_MIN_EVIDENCE_SCORE` threshold only catches clearly unrelated questions. Out-of-scope
  questions with related wording are handled by the prompt's scope rules and the citation
  validator.
