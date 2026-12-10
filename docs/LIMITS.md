# Limits and known issues

What VeriClaim does not do, what is not measured, and where its numbers come from. The decisions behind these limits
are in [DECISIONS.md](DECISIONS.md); measured numbers are in [`eval/report.md`](../eval/report.md).

## Not built

| Item | Status | Why |
|---|---|---|
| **Audio** (voice message → transcript → evidence) | **Not built** | Skipped to spend the time on measurement; the kit requires two modalities and three are covered (form, photos, documents). Audio uploads are rejected with 415. See DECISIONS.md. |
| Detection / segmentation models (YOLO-World, SAM) | Not built | Cloud models only; damage is read by a vision LLM |
| Reranker and local embedding models | Not built | Cloud models only; 5 clauses do not need a reranker |
| Home, liability and health claim chains | Not built | Auto claims only; other domains are routed out as `out_of_domain` |
| Authentication and authorisation | Not built | Prototype: every endpoint is open, including `/api/demo/reset`, review actions and the claim list |
| Supabase, Langfuse | Not built | SQLite and the `llm_calls` table cover the prototype's needs |

## Scope of the decisions

- Auto claims only. Only the incident types `collision` and `mechanical_failure` can be decided. `theft`, `glass`
  and `other` always go to human review ("no clause for this type"), even when the policy lists the coverage, because
  the synthetic contract has no clause for them.
- One synthetic contract with 5 clauses. Retrieval over 5 chunks says little about real legal text (cross-references,
  amendments, negations).
- Thresholds and weights are **hand-set**: fraud thresholds 0.35 / 0.60, the signal weights, the 0.70 confidence floor,
  the severity caps (`SEVERITY_MAX_AMOUNT`) and the 1.5 amount ratio. They were set on the 4 visible cases and the dev
  split, and measured on the frozen test split.
- The tabular fraud model (Kaggle CC0) was trained on another population (US claims, 1994–1996, different products
  and deductibles), without the fault field our form does not collect. It is weak (test PR-AUC 0.10 vs a 0.06 base
  rate) and is shown as information only; it lowered fraud F1 on the dev split when added to the score.
- The fraud score detects **contradictions in the file** (amount vs estimate, dates, severity vs amount, prior claims).
  It is a review trigger, not a fraud finding. It does not see networks, repair-shop patterns or claimant history in
  other systems.

## Evaluation

- The bench (`eval/`) uses **synthetic claims built from hand-written templates**. Its labels encode the contract and
  our routing policy; it measures whether the system applies that policy on varied inputs (wording, language, amounts,
  dates, missing or broken files, injections), not whether the policy is right for real claims.
- Generated photos are SVG drawings, and the generator reuses the same drawing for the same zone and severity: the
  bench sees about ten distinct images, so it tests vision on little variety, and one misreading repeats in every
  case that uses that drawing (all 5 wrong live answers come from the "front left door" drawing, whose mark sits on
  the middle panel). Real photos (VehiDE) appear only in the dev split.
- Vision on real photos (`eval/vision_eval.py`, VehiDE validation, gemini/gemini-3.5-flash-lite): the held-out report half
  was not measured (67 of 75 calls failed on the free-tier quota). On the dev half, damage-free crops
  are read as damaged most of the time (undamaged only 38 % with the shipped setting).
  Severity labels are a proxy, negatives are crops of damaged cars, non-car images are drawings, zones are not scored.
- The live numbers are for **gemini-3.5-flash-lite** on every role, which is now also the default configuration
  (free tier). The setup recommended with a paid tier (gemini-3.6-flash + gpt-6-luna) has no bench numbers: its
  free-tier daily quotas (20 and 50 requests) were used up (DECISIONS.md).
- Per-claim latency in the bench includes cache hits (40 % of the test calls): identical drawings and repeated
  perturbations replay cached answers.
- Fraud labels are routing labels on synthetic contradictions, not confirmed fraud. The fraud-review F1 of 1.00
  rests on 3 test positives that all carry two large planted contradictions: it is too easy to mean much. The 10
  harder near-threshold cases (`eval/fraud_hard.py`, dev only) were run in mock mode only; nothing here measures
  subtle or real fraud.
- The test split has 40 cases: per-scenario numbers rest on 1–5 cases. One live run per case; live answers vary
  between runs and are then cached, so reruns replay them.
- In **mock mode** the vision stub reads the hints written in the SVG `<title>/<desc>` and the text stub echoes the
  template. Mock numbers test the pipeline, not the models; the dashboard says which mode produced the numbers.
- Not measured: real claims, real fraud, audio. The comparative LLM judge is **pending**: the only provider other
  than the explanation writer (OpenAI) had no quota left on the run day; its 20 inputs are stored in
  `eval/results.json` and `make judge` runs it.

## Models, cost and latency

- Vision severity varies by model: a fallback answer can read "minor" where the primary read "moderate", which can trip
  the severity/amount indicator and send a claim to review.
- Above a per-minute quota LiteLLM retries, then uses the fallback provider. Latency depends on the account's quotas
  and provider load (about 7 s per photo on gemini-3.5-flash-lite, about 17 s on gemini-3.6-flash, up to 35 s when the
  primary returns 503 and the fallback answers).
- LiteLLM reports $0 for gemini-embedding-001, so embedding cost is not counted.
- The LLM disk cache never expires. A cached answer is replayed for the same prompt, model names and file bytes; the
  key does not include the reasoning effort, so clear the cache after changing `VISION_REASONING` or `TEXT_REASONING`.
- Free-tier keys (seen 2026-12-10): gemini-3.6-flash 20 requests/day, gpt-6-luna 50/day and 10/minute,
  gemini-3.5-flash-lite 15/minute. The default runs on flash-lite only, with the same model as fallback: there is no
  second provider, so a Gemini outage or quota error sends claims to human review (`llm_unavailable`).
- If the embedding call fails, retrieval falls back to BM25 only without a visible flag on the claim; the embedding
  quota was not checked again on 2026-12-10 (no live calls after the evaluation runs).
- `explanation_source` reads `"llm"` in mock mode even though the stub only echoes the template.

## Running it

- Single process: the SSE wake-up (`asyncio.Condition`) and the upload rate limiter are in memory, so more than one
  uvicorn worker would break live SSE wake-ups and per-IP limits.
- Pipelines run as FastAPI background tasks: no queue and no resume. A claim interrupted by a restart stays `running`.

## Data handling

- The history signal counts only claims uploaded to this instance on the same `policy_id`.
- A policy embedded in a claim file without dates gets validity **assumed** (confidence 0.75).
- With several different labelled totals in one estimate, the first is used, with confidence 0.5 and human review.
- The estimate reference is extracted from accent-folded, lowercased text (`DEV-001` becomes `dev-001`).
- Policy evidence uses `source_type: "contract"`, the closest kit value, although it comes from the policy record.
  Prior-claim evidence uses `history`, which only the extended schema allows (see DECISIONS.md).
- The French letter's template paragraph is unaccented French, to match the existing letter text.
