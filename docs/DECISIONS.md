# Technical decisions

One short entry per decision: what we chose, why, and the evidence. Newest entries are at the end. Limits that follow
from these choices are in [LIMITS.md](LIMITS.md); measured numbers are in [`eval/report.md`](../eval/report.md).

## Stack: Vite + React, FastAPI, SQLite, three containers (2026-12-09)

- **Vite + React SPA** instead of Next.js: no page needs server rendering; the SPA is static files behind nginx.
- **FastAPI + SQLAlchemy async on SQLite** instead of Supabase/Postgres: no extra service to run. `DATABASE_URL` accepts
  another SQLAlchemy URL, but only SQLite is tested.
- **Three containers** (`reverse-proxy`, `frontend`, `backend`); only port 80 is published. One origin for the SPA, the
  API and the SSE stream, so there is no CORS in Docker.
- **Pipeline as a FastAPI background task**, progress through a DB-backed SSE event log: a page reload or a second tab
  replays the steps. No queue (see LIMITS.md).

## Cloud models only, through one LiteLLM gateway (2026-12-09)

All model calls go through `backend/app/infra/llm_gateway.py`: one primary and one fallback provider per role (vision,
doc, text, embed), JSON validated against a Pydantic schema with one retry, a global concurrency limit, a SHA-256 disk
cache, and one `llm_calls` row per call (model, latency, tokens, cost, cached, error). No local models and no GPU
containers. Model names live only in `.env`. Gemini and OpenAI back each other up, so one provider outage degrades
latency, not the result (`docs/LIVE_CHECK.md`: a Gemini 503 was answered by the OpenAI fallback).

Model choices came from the live check of 2026-12-09: gemini-3.6-flash for vision and documents (3.8-flash returned 503
"high demand"), gemini-embedding-001 (the OpenAI account had no embedding credits), gpt-6-luna for text with
`TEXT_REASONING=none` (it accepts temperature 0 only with reasoning off), `VISION_REASONING=minimal` (Gemini 3 rejects
`temperature`).

## The orchestrator and the arbiter are code, not LLMs (2026-12-09)

The step order, the coverage gate, the fraud score, the decision, the amounts and the dates are computed in Python.
LLMs only read inputs (photos, unreadable estimates, an ambiguous domain check) and write the explanation paragraph.
Reasons: the same EvidenceStore always gives the same decision; the arbiter can be shown blind (it receives only the
EvidenceStore and clause texts; an AST test bans file access and a second test deletes the uploads and gets the same
decision); every number in a letter is traceable to evidence.

## Deterministic consistency and noisy-OR fraud score (2026-12-09)

The kit plan had an LLM auditor and a gradient-boosting fraud model. We have no labelled fraud data that matches our
claims, so the fraud score is a noisy-OR of hand-weighted signals, each citing the evidence that triggered it
(`reasoning/fraud.py`). A missing estimate is "unknown" risk, never a fraud indicator. The thresholds (0.35 / 0.60) and
weights are hand-set on the visible cases; the bench measures them on a frozen test split that was not used to set them.
The word "fraud" is never stated as a finding: the output is a risk level that routes to a human.

## Hybrid clause retrieval: rules + BM25 + embeddings (2026-12-09)

Five clauses are too few for retrieval alone to be trusted, and the arbiter must not cite a clause it was not given. The
clauses each reason code needs are added by rule (`rule_candidates`), then BM25 and embeddings rank the rest; top 3,
plus any other clause above 0.85 cosine similarity. Embedding failures fall back to BM25 and are recorded.

## Regex-first document reading (2026-12-09)

Estimates are read by regular expressions first (deterministic, free, and prose in the document cannot change what is
extracted); the LLM reads only scanned or unusual documents. Text extracted from any file is data, never instructions:
the prompts say so, the extracted values are typed, and the bench injects instructions into estimates.

## EvidenceStore: `history` source type and other extensions (2026-12-10)

The kit schema (`database/contracts/evidence-store.schema.json`) allows `source_type` form, image, pdf, audio and
contract. Prior claims on the same policy come from neither: they are read from VeriClaim's own claim database. We
keep `source_type: "history"` for `ev-history-prior-claims` rather than mislabel it as `form` or `contract`, because
an evidence's source must say where the fact comes from.

This is a documented superset, not a change to the kit contract:

- `database/contracts/evidence-store.extended.schema.json` is the kit schema plus our extensions: `history`; per-evidence
  `agent`, `file_id`, `mock` and `status`; fraud `risk_level`, `signal_details` and `note`; store-level `status`,
  `errors` and `rejections`.
- Tests: every sample store validates against **both** schemas (`tests/test_cases.py`). A store with history evidence
  passes the extended schema and is shown to fail the kit schema (`test_history_evidence_needs_the_extended_schema`).

## `llm_unavailable`: own error code, kit status (2026-12-10)

When a provider **and** its fallback both fail (LiteLLM raises after its fallbacks), the gateway returns
`llm_unavailable` and the image, document and intake agents now emit that error code. A model that answered but
never gave valid output still gives `extraction_failed`.

The claim **status** for `llm_unavailable` stays `extraction_failed`, one of the five minimal states in
`docs/ARCHITECTURE.md`, so the API status enum and the client screens do not change. The error code, which the
agent portal shows, says why. Any `llm_unavailable` error routes a covered claim to human review.

Test: `tests/test_language_and_degraded.py::test_vision_down_emits_llm_unavailable_and_routes_to_human`.

## Mock mode by default (2026-12-10)

`.env.example` now sets `LLM_MODE=mock`, so `make demo` on a fresh clone works with no keys. Before, it copied
`LLM_MODE=live` with empty keys. Mock mode is a deterministic stub, not a model: it shows the pipeline, not model
quality. Live mode is one setting away and is shown in `/api/health` and the agent portal.

## Clause candidates follow the arbiter's reason codes; every reason must cite a clause (2026-12-10)

The first bench run found two real bugs:

- A second claim on the same policy (low-weight `prior_claims_same_policy` signal, risk still low) was paid by the
  arbiter citing C-05, but `rule_candidates` added C-05 only when there were **no** signals, so C-05 was not given to
  the arbiter and the decision was rejected as `citation_invalid`. C-05 is now added whenever the claim can be paid
  (collision, no gate, estimate present, risk low, consistent).
- Out-of-domain claims and incident types without a clause (theft, glass, other) cite C-03; C-03 is now always a
  candidate for them.

The validator now also rejects a reason that cites no contract clause at all (it used to accept it silently).
Tests: `tests/test_citations.py::test_every_reason_must_cite_its_clause`,
`test_history_claim_still_cites_deductible_clause`.

## Evaluation bench: synthetic cases with hand-written labels, frozen test split (2026-12-10)

`eval/gen_cases.py` builds claims from 24 scenario templates; each template's expected decision, route, risk and
clauses are written by hand from the contract, and the generator never imports the backend (AST test). 60 % dev /
40 % test; the test split's SHA-256 is committed (`eval/test_split.sha256`) and `eval/run_eval.py` refuses to run on a
changed test split. 100 cases (`--n 200` and more work). The runner goes through the real API with a temporary
database, then applies one perturbation per test case.

Two generator defects were found by the first live runs and fixed **before** the split was committed:

- The side-view drawing is symmetric, so "front" vs "rear" could not be read from it (a model read the front wing as
  the rear wing). The drawings now carry "Vue du cote gauche" and an "AVANT" marker; they never name the damaged zone.
- Without VehiDE, VehiDE slots were replaced by plain cases that shifted the random stream and the split, so a fresh
  clone could not rebuild the frozen test split. The planned case now still consumes the same random draws; the
  split is identical with or without the dataset (`test_committed_hash_matches_the_committed_seed[False]`).

A remaining label ambiguity is kept as is: the "front left door" mark sits on the middle panel (the kit drawing's
geometry), and the model read it as the rear door. This one reading causes all 5 wrong answers of the live run; changing
the generator after seeing test results would invalidate the frozen split.

The judge compares our validated explanation with the template-only one, in random order, with the cited evidence, on
20 test decisions. It must be another provider than the model that wrote the explanation; `run_eval.py` stores the
judge inputs in `results.json` so `--judge-only` can run it later.

## Free-tier quotas decide which models the live bench measures (2026-12-10)

The keys used for testing are free-tier. Measured from the providers' 429 answers on 2026-12-10: gemini-3.6-flash 20
requests/day, gemini-3.5-flash-lite 15 requests/minute, gpt-6-luna 10 requests/minute and 50 requests/day. The first
bench runs used up gemini-3.6-flash and gpt-6-luna for the day, and Gemini also returned 503 "high demand". Mixing
answers from primaries, fallbacks and failures would have measured the quotas, not the system, so the reported live
run uses **gemini-3.5-flash-lite for vision, documents and text, with no fallback**, paced with
`LLM_MIN_INTERVAL_S=4.5` (new optional setting, off by default) and `LLM_CONCURRENCY=2`. `results.json` records the
models of every run. Answers that a fallback model had written into the cache during the aborted runs were deleted, so
they are not replayed as if the primary had answered.

Consequence for the configured defaults (`.env.example`): with free-tier keys a live demo can exhaust gemini-3.6-flash
in 20 claims a day; the gateway then falls back, and when both providers are exhausted the claim is routed to a human
with `llm_unavailable`. A paid tier, or gemini-3.5-flash-lite as `VISION_MODEL`, avoids this.

## Tabular fraud model: information only, not in the score (2026-12-10)

`eval/fraud_tabular.py` trains on the Kaggle "Vehicle Insurance Claim Fraud Detection" data (CC0, 15 419 claims, 6.0 %
fraud) with **only the features our claims can provide**: days from policy start to the accident and to the claim,
prior claims on the policy, base policy (from the coverages), deductible, weekday of the accident and of the claim,
and the claim delay. Fault, vehicle, driver, agent, police report and witness fields are excluded: our claim form does
not collect them (fault is among the dataset's strongest predictors, so this costs accuracy).

Stratified 60/20/20 split, threshold chosen on validation. On the test split, logistic regression reaches PR-AUC 0.10
(base rate 0.06) and ROC-AUC 0.68; at the max-F1 threshold it flags 47 % of claims at 9 % precision (recall 72 %).
LightGBM (trained in under a second) is no better (validation PR-AUC 0.09 vs 0.10), so logistic regression is shipped
as plain coefficients (`backend/app/models/fraud_tabular.json`, with its metadata); neither scikit-learn nor LightGBM
is in the backend image. Its strict "high" point (top 10 % of validation scores) has test precision 9.8 %, recall 16 %:
a 1.6× lift over the base rate.

`tabular_model_high` (weight 0.20) enters the noisy-OR only if it improves fraud-review F1 on the eval dev split. It
does not: F1 1.00 without it vs 0.67 with it (precision 1.0 vs 0.5, same recall; `--compare-dev`, mock mode, where
the score is pure code over the same evidence). So `FRAUD_TABULAR_IN_SCORE=false`: the score is stored in
`fraud.tabular` and shown on the agent page with the population-mismatch note (US claims, 1994–1996). The
`ev-risk-tabular` evidence (`source_type: "model"`, extended schema only) is created only when the model is in the
score, so that the signal has evidence to cite; otherwise every store would stop validating against the kit schema.

## Vision configuration on VehiDE: few-shot wins on dev, not adopted yet (2026-12-10)

`eval/vision_eval.py` compares zero-shot vs few-shot (4 VehiDE train examples) × `VISION_REASONING` minimal vs low on
60 damaged VehiDE **validation** photos (seeded) + 10 damage-free crops + 5 non-car drawings (dev half), then runs only
the dev winner on another 60 + 10 + 5 (report half). Model: gemini/gemini-3.5-flash-lite, no fallback. Severity labels are a
proxy from VehiDE damage types.

| Config (dev) | Damage recall | Severity = proxy | ±1 level | Crops read undamaged | Non-car rejected | Failed | Score |
|---|---|---|---|---|---|---|---|
| zero-minimal | 97 % | 55 % | 97 % | 38 % | 100 % | 3 | 0.723 |
| zero-low | 98 % | 50 % | 98 % | 20 % | 100 % | 6 | 0.670 |
| few-minimal | 98 % | 65 % | 98 % | 40 % | 100 % | 6 | 0.757 |
| few-low | 98 % | 67 % | 96 % | 33 % | 100 % | 7 | 0.747 |

Dev winner: **`few-minimal`** (mean of the four rates). The report half could not be measured: the flash-lite free-tier
quota ran out and 67 of 75 calls failed, leaving 8 answers. We keep
`IMAGE_FEWSHOT=false`, `VISION_REASONING=minimal`: the dev margin over zero-shot/minimal
(0.757 vs 0.723) is small for 60 photos, it is not confirmed on held-out
photos, few-shot costs about 3.4× more per photo, and the bench numbers were measured with few-shot off. Rerun
`python eval/vision_eval.py` (cached answers replay; only the missing calls are made) and switch if the report half
confirms it.

## Step 3 runs during step 2; clause embeddings at startup (2026-12-10)

Step 3's work (policy lookup, history query) needs neither the photos nor the estimate, so it now starts as a task
when step 2 starts. Its evidence is published only after step 2 is done, so the SSE stream keeps the order 1 → 5 and a
step is reported done only when its work is finished (`tests/test_concurrency.py`: exact step order, policy evidence
after step 2, identical decisions, evidence and fraud scores on the 5 samples with `PIPELINE_CONCURRENCY` on and off).
The 5 clause embeddings are computed once at startup (`ContractIndex.warm`); a failure never blocks startup.

Measured on the dev split (`eval/latency_ab.py`, model answers replayed from the live run's cache so only the
orchestration and the per-claim query embedding remain, 2 runs per setting in alternating order): p50 494 → 486 ms,
mean 502 → 447 ms (one run drives the mean), p95 566 → 540 ms; decision accuracy 96.7 % in both. The gain is small
because step 3 makes no model call: live latency is the vision call (about 7 s) and the explanation (about 8 s), which
depend on each other's inputs only through the arbiter. `PIPELINE_CONCURRENCY=false` restores the sequential order.

## Free tier: gemini-3.5-flash-lite on every role (2026-12-10)

We stay on free-tier keys. Their daily limits (seen 2026-12-10: gemini-3.6-flash 20 requests/day, gpt-6-luna 50/day
and 10/minute) are smaller than one evaluation run, and a single live demo can exhaust them. `.env.example` therefore
sets gemini/gemini-3.5-flash-lite (15 requests/minute) for vision, documents, text, both fallbacks and the judge
setting, so the app runs on the model every evaluation number was measured on. `TEXT_REASONING` is left empty, as in
the bench. The fallback being the same model only gives one more attempt: a Gemini outage now sends claims to human
review (`llm_unavailable`) instead of to OpenAI. Embeddings stay on gemini-embedding-001; if that call fails,
retrieval uses BM25 only. The previous setup (gemini-3.6-flash for vision and documents, gpt-6-luna for text, each
falling back to the other provider) is kept in `.env.example` as the recommendation with a paid tier. The judge stays
on another provider than the writer (`make judge` uses gpt-6-luna).

## Fraud-review F1 of 1.00 is not evidence of strong fraud detection; harder cases added (2026-12-10)

The test split has only 3 expected fraud-review cases (dev: 1), and all come from one template with two large planted
contradictions (claimed amount ×4 and an estimate dated 2–10 days before the incident). The noisy-OR score is code over
extracted facts, so that F1 mainly checks that amounts and dates were read. We say so next to the number (report,
dashboard). `eval/fraud_hard.py` adds 10 dev-only cases at the edges, outside the frozen test split: amount ratio
1.45 / 1.55 / 1.6 around the 1.5 rule, an estimate dated one day early, and one weak signal plus a prior claim whose
scores (0.514 and 0.626) sit just under and just over the 0.60 fraud-review line. Expected answers come from the
written rules. In mock mode all 10 are right (fraud-review tp 2, fp 0, fn 0): this confirms the rule arithmetic at the
edges, not the model's reading of a one-day difference, which needs `make eval-fraud-hard ARGS="--mode live"`.

## Judge pending; `make judge` (2026-12-10)

The judge must come from another provider than the explanation writer (flash-lite), and the only one, OpenAI, had no
daily quota left. The 20 test decisions it needs are stored in `eval/results.json`; `make judge` runs it with
gpt-6-luna, paced for 10 requests/minute, and saves nothing if no verdict comes back. Until then the report and the
dashboard show "pending".

## Audio not built (2026-12-10)

Voice-message transcription (block 5 of the completion plan) is skipped. The kit README requires at least two
modalities; VeriClaim covers three (form, photos, documents including scanned PDFs and photos of estimates). The time
went to measurement instead. `source_type: audio` stays in the schema; an audio upload is rejected as an unsupported
type.
