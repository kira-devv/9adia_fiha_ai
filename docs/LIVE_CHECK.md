# Live check: 2026-12-09 (LLM_MODE=live, `make eval-official`)

All 4 official cases pass on decision, route, risk level and required clauses.

| Case | Result | Risk | Latency | Cost (USD) | Models that answered |
|---|---|---|---|---|---|
| SYN-001 | covered / automatic | low | 19.7 s | 0.00123 | gemini-3.6-flash (photo), gpt-6-luna (explanation), gemini-embedding-001 |
| SYN-002 | undetermined / human_review | unknown | 8.8 s | 0.00030 | gpt-6-luna (photo, fallback after a Gemini 503), gpt-6-luna, gemini-embedding-001 |
| SYN-003 | undetermined / fraud_review | high (0.77) | 2.2 s | 0.00012 | photo read from the SHA-256 cache, gpt-6-luna, gemini-embedding-001 |
| SYN-004 | not_covered / automatic | low | 2.2 s | 0.00006 | gpt-6-luna, gemini-embedding-001 |

With VehiDE few-shot on (`IMAGE_FEWSHOT=true`), SYN-001 failed once: the photo, read by the gpt-6-luna fallback, came back "minor", which trips the hand-set severity/amount indicator. Few-shot is therefore off by default until `eval/run_eval.py` compares zero-shot and few-shot on VehiDE.

Cost per claim is $0.0001–0.0012, mostly the vision call. Cached reruns cost $0 for the photos. LiteLLM reports $0 for gemini-embedding-001, so that price is not counted. Latency comes from Gemini load: about 17 s for one photo on gemini-3.6-flash, up to 35 s when 3.8-flash returned 503s before falling back.

## Findings that changed the configuration

- **gemini-3.8-flash** returned 503 "high demand" and timed out, so `VISION_MODEL` and `DOC_MODEL` became `gemini/gemini-3.6-flash` (same price). The fallback to `openai/gpt-6-luna` works for images.
- **OpenAI embeddings** returned 429 "no credits remaining", so `EMBED_MODEL` became `gemini/gemini-embedding-001`. Embedding failures are now recorded as failed calls, and RAG falls back to BM25.
- **Temperature and reasoning:**
  - `gpt-6-luna` accepts temperature 0 only with `reasoning_effort=none`, so `TEXT_REASONING=none` and the explanation runs at temperature 0.
  - Gemini 3.x rejects `temperature` entirely, so `VISION_REASONING=minimal` and no temperature is sent.
  - The gateway sends temperature 0 only where the provider accepts it.
- **LLM explanations** in live mode cited only valid IDs: 0 regenerations across the 4 cases.
