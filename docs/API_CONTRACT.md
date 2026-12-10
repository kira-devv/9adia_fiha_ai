# VeriClaim API contract

This is the frozen interface between the backend (`backend/`, person A) and the frontend (`frontend/`, person B).

The **source of truth** is the Pydantic models in `backend/app/domain/`. `frontend/src/api/types.ts` mirrors them field for field. If you change one, change the other in the same commit, together with this file.

Example outputs for the 4 synthetic cases are in `docs/results/official-cases.json` (`make eval-official`).

- Base URL: `VITE_API_URL`, `http://localhost:8000` in local dev. In Docker the nginx reverse proxy (`reverse-proxy/`) serves the frontend and `/api` from the same origin (`http://localhost`).
- No authentication. JSON keys are `snake_case`. Dates are ISO 8601 (`YYYY-MM-DD`) and timestamps are ISO 8601 UTC with a `Z`.
- Errors always use the `ApiError` body: `{ "code": "...", "message": "...", "details": [{ "file": "x.png", "message": "..." }] }`.

## Endpoints

| Method | Path | Request | Response |
|---|---|---|---|
| POST | `/api/claims` | multipart (below) | `202 CreateClaimResponse` · `400/413/415/429 ApiError` |
| GET | `/api/claims?route=&status=&source=` | optional filters; `route` and `status` accept a comma-separated list | `200 ClaimSummary[]`, newest first |
| GET | `/api/claims/{claim_id}` | | `200 ClaimDetail` · `404` |
| GET | `/api/claims/{claim_id}/events` | header `Last-Event-ID` is optional | `text/event-stream` (see SSE) |
| GET | `/api/claims/{claim_id}/files/{file_id}` | | the file bytes (PNG for images, original for documents), with `nosniff` |
| GET | `/api/claims/{claim_id}/letter.pdf` | | `application/pdf` (`409` if no letter yet) |
| POST | `/api/claims/{claim_id}/review` | `ReviewRequest` JSON | `200 ClaimDetail` |
| GET | `/api/samples` | | `200 SampleInfo[]` |
| POST | `/api/samples/{sample_id}/run` | | `202 CreateClaimResponse` (a new claim with `source: "sample"`) |
| POST | `/api/demo/reset` | | `200 {"deleted": n}`: deletes all claims, events and uploads; the LLM cache is kept |
| GET | `/api/metrics` | | `200 MetricsResponse` |
| GET | `/api/eval/results` | | `200` content of `eval/results.json`, or `404` if not run yet |
| GET | `/api/health` | | `200 {"status":"ok","llm_mode":"live"\|"mock","version":"..."}` |

### POST /api/claims (multipart/form-data)

| Field | Type | Rule |
|---|---|---|
| `policy_id` | string | required, max 64 chars |
| `incident_date` | `YYYY-MM-DD` | required, not in the future |
| `incident_type` | `collision\|mechanical_failure\|theft\|glass\|other` | required |
| `description` | string | required, 3–2000 chars |
| `claimed_amount_eur` | number | optional, 0 – 1,000,000 |
| `language` | `fr\|en` | optional, default `en` |
| `files` | file (repeatable) | 0–10 files, ≤ 10 MB each, ≤ 30 MB total; `.png .jpg .jpeg .webp .svg .pdf .txt` |

The server checks the extension **and** the magic bytes. A security failure rejects the **whole request** and stores nothing:

| Failure | Response |
|---|---|
| Wrong type or extension/magic mismatch | `415 invalid_input` |
| Dangerous SVG | `400 invalid_input` |
| File or total size over the limit | `413 file_too_large` |
| More than 10 uploads per minute from one IP | `429 rate_limited` |

`details[].file` names the offending file.

A **quality** failure is accepted and goes through the pipeline: a corrupt or tiny image, or a PDF with no text, gets `FileInfo.status = "low_quality"`. That gives a usable degraded state and routes the claim to human review.

## Models

See `backend/app/domain/*.py` for the exact fields. Summary:

- **ClaimDetail** has these fields:
  - `claim_id`, `created_at`, `updated_at`
  - `source` (`upload|sample`), `sample_id`
  - `pipeline_state` (`queued|running|done`), `status` (`ClaimStatus`)
  - `form` (`ClaimForm`), `files` (`FileInfo[]`)
  - `evidence_store`, which also holds `fraud`, `consistency`, `errors` and `rejections`
  - `clauses` (`Clause[]`), `decision` (`Decision|null`), `letter` (`Letter|null`)
  - `steps` (`StepStatus[]`, 5 entries), `timeline` (`TimelineEntry[]`), `review` (`Review|null`)
  - `metrics` (`ClaimMetrics`), `normalization_notes` (`string[]`)
- **ClaimStatus**: `ok | invalid_input | low_quality | extraction_failed | citation_invalid | needs_human_review`. This is the worst state reached; `ok` means the automatic path.
- **Decision**:
  - `decision` (`covered|not_covered|undetermined`), `route` (`automatic|human_review|fraud_review`)
  - `reasons[]`: `{code, text, citations[], values[{field, value, evidence_id}]}`
  - `citations[]`: the union of the reasons' citations
  - `confidence`, `eligible_amount_eur`, `needs_human_review`
  - `explanation`, `explanation_source` (`llm|template`), `regenerations`
- **Evidence**:
  - Schema fields: `evidence_id` (`ev-…`), `source_type` (`form|image|pdf|audio|contract|history`), `source_ref`, `claim`, `confidence`, `attributes`
  - Extensions: `agent`, `file_id`, `mock`, `status`
- **Fraud**: `score` (0..1, noisy-OR), `signals` (signal ids), `risk_level` (`low|medium|high|unknown`), `signal_details[]` (`{signal_id, weight, description, evidence_ids}`), `note`.

### Evidence ID conventions (stable, citable)

| Agent | IDs |
|---|---|
| FormAgent | `ev-form-incident-date`, `ev-form-incident-type`, `ev-form-description`, `ev-form-claimed-amount`, `ev-form-declared-at` |
| PolicyAgent | `ev-policy-coverage`, `ev-policy-deductible`, `ev-policy-validity` |
| ImageAgent | `ev-image-01`, `ev-image-02`, …: one per image, **including "no damage"**. `attributes`: `{damage: bool, zone: str, severity: none\|minor\|moderate\|severe}` |
| DocAgent | `ev-pdf-estimate-amount`, `ev-pdf-estimate-date`, `ev-pdf-estimate-reference`, `ev-pdf-estimate-zone`. With several documents, `ev-pdf-02-estimate-amount`, and so on |
| History | `ev-history-prior-claims`, with `attributes: {policy_id, claim_ids: [...], window_months: 12}` |

Clause IDs `C-01` … `C-05` come from `database/synthetic-dataset/contracts/auto-policy-synthetic.md`.

### Frontend display rules

- Never show the word "fraud" to the client. A `fraud_review` route displays as "Your claim needs a review by our team", and risk is described as "risk indicators that require review".
- **Page 3 banner comes from `decision.route` and `decision.decision`, never from `status` alone:**

  | `route` | `decision` | Banner |
  |---|---|---|
  | `automatic` | `covered` | green, "Your Claim is Covered" |
  | `automatic` | `not_covered` | neutral, "Your claim is not covered" |
  | `human_review` or `fraud_review` | any | amber, "Your claim needs a review by our team" |

  `status` values `invalid_input`, `low_quality`, `extraction_failed` and `citation_invalid` mean "needs a review" for the client, never an error screen. SYN-002 is the reference case: it has `status: invalid_input` (incomplete file, per ARCHITECTURE.md), an amber banner and the text "needs a review". The raw `status` and `errors` are shown only in the agent portal.
- - `eligible_amount_eur` is `null` when the decision is `undetermined`, and `0` when the claim is `not_covered`.
- `FileInfo.url` is relative to `VITE_API_URL`.
- Citation chips use `decision.citations`. An `ev-…` chip opens `evidence_store.evidences[evidence_id]`; a `C-..` chip opens `clauses[clause_id]`. An unknown ID must never appear, because the backend validator guarantees it.

## SSE: `GET /api/claims/{id}/events`

Headers: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`.

```
id: 7
event: step
data: {"step":"analyzing_photos","state":"running","message":"Our system is reviewing your car photos.","ts":"2026-12-09T10:00:02Z"}

: heartbeat            <- comment every 15 s
```

- On connect, the server **replays every stored event** with `seq > Last-Event-ID` (or all of them), then streams live events. After `done`, it closes the stream.
- Event types and payloads (`backend/app/domain/events.py`):

| `event:` | `data` |
|---|---|
| `step` | `{step, state: pending\|running\|done\|failed, message, ts}` |
| `evidence` | `{evidence: Evidence, ts}` |
| `error` | `{error: PipelineError, ts}` |
| `decision` | `{decision, route, risk_level, fraud_score, eligible_amount_eur, confidence, ts}` |
| `done` | `{claim_id, status, decision, route, ts}`: the last event; the client should then `GET /api/claims/{id}` |

- The steps are `reading_claim`, `analyzing_photos`, `checking_policy`, `verifying_consistency` and `preparing_result`. Each one emits `running` and then `done` or `failed`. A `failed` step does **not** stop the pipeline.

## Review: `POST /api/claims/{id}/review`

```json
{ "action": "override", "comment": "Estimate confirmed by phone", "reviewer": "Agent Demo",
  "override_decision": "covered", "override_route": "automatic" }
```

- `approve` keeps the decision.
- `override` requires `override_decision`.
- `request_info` keeps the decision `undetermined`.

The pipeline output is never changed. The review is stored next to it, in `review`, and adds a `reviewed` timeline entry.
