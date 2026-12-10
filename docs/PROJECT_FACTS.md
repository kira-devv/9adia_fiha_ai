# VeriClaim: project facts

Raw material for the README. Every statement below was checked against the code, config, data files and test
runs on **2026-12-10**, unless it is marked **unknown** or **not built**. Paths are relative to the repo root.

Sources checked: `backend/app/**`, `backend/tests/**`, `backend/scripts/**`, `frontend/src/**`, `docker-compose.yml`,
`Makefile`, `.env.example`, `reverse-proxy/`, `database/**`, `docs/*.md`, `docs/results/*.json`, the project docx and
`docs/design/*.png`. I also did these runs myself:

- `make test`-equivalent: `LLM_MODE=mock pytest -q` in `backend/` gave **80 passed in 7.88 s** (first version of this
  file; 111 after blocks 1–2 of the completion plan, section 13).
- `ruff check app tests`: all checks passed.
- `npx tsc -b` in `frontend/`: exit 0.
- All 5 sample claims run in **mock mode** through the real app (ASGI client, temp DB). Section 3 uses that output.

The first version made no live LLM calls. Its live numbers come from `docs/LIVE_CHECK.md`,
`docs/results/official-cases.json` and the local DB `database/storage/vericlaim.db`, all dated 2026-12-09. The bench
numbers in section 12 come from the live run of 2026-12-10 (`eval/results.json`).

> Note on numbering: the brief asked for code-vs-plan differences in "section 12", but section 12 is datasets. The
> differences are in **section 15**.

---

## 1. Purpose

VeriClaim is a prototype that turns a **car-insurance claim** into a **traceable decision file**. A claim is a form, damage photos and a repair
estimate as `.txt`, PDF or a photo of a paper estimate. The decision file contains:

- a coverage decision (`covered` / `not_covered` / `undetermined`)
- a route (`automatic` / `human_review` / `fraud_review`)
- reasons that cite evidence IDs (`ev-…`) and contract clauses (`C-0x`)
- an explainable risk score
- an eligible amount computed in code
- a letter (EN/FR) with a PDF download

The insurer "VeriClaim Mutual" is fictional and all data is synthetic (`frontend/src/components/Layout.tsx` footer,
`backend/app/reasoning/letter.py`).

Two portals, one React app (`frontend/src/App.tsx`), no authentication:

- **Client portal**: `/claim/new`, `/claim/:id/processing`, `/claim/:id`, `/claims`, `/how-it-works`. The client never
  sees the word "fraud" or a raw status code: any review route shows as "Our team will review your claim", and a
  contradiction as "Some details don't match and need checking".
- **Agent portal**: `/agent` (review queue + demo runner + metrics), `/agent/:id` (full EvidenceStore, reasons,
  clauses, errors, rejections, raw JSON, approve/override/request-info), `/agent/eval` (evaluation dashboard over
  `eval/results.json`, see section 12).

### Hackathon requirements covered

Sources: `docs/BRIEF.md`, `docs/README.md`, `docs/SUBMISSION.md`, `docs/Sinistres_Fraude_VeriClaim_Fiche_Projet_Hackathon 1 1.docx`.

| Requirement | Status | Where |
|---|---|---|
| Validate the incoming file | Done | `backend/app/infra/security.py`, `backend/app/routers/uploads.py`, `backend/app/agents/intake.py` |
| ≥ 2 modalities | Done: form + image + document (txt/PDF/photo of estimate). **Audio: not built** | `agents/form_agent.py`, `agents/image_agent.py`, `agents/doc_agent.py` |
| Structured EvidenceStore | Done, kit schema plus documented extensions | `backend/app/domain/evidence.py` |
| Contract RAG with citations | Done: BM25 + embeddings, verbatim clauses, 3-level validator | `reasoning/rag.py`, `reasoning/validator.py` |
| Explainable fraud score | Done: noisy-OR over named indicators, each citing evidence | `reasoning/fraud.py`, `reasoning/consistency.py` |
| Decision + letter | Done | `reasoning/arbiter.py`, `reasoning/letter.py` |
| Route ambiguous/risky cases to a human | Done | `reasoning/arbiter.py` |
| Missing file / contradiction / invalid output handled | Done, all three, tested | `tests/test_robustness.py`, `tests/test_citations.py` |
| Parallel orchestration | Done: image and document agents in parallel; step 3 (policy, history) runs during step 2 with the SSE order kept; clause embeddings at startup | `backend/app/orchestrator.py`, `tests/test_concurrency.py` |
| Arbiter blind to raw files | Done, tested structurally and behaviourally | `tests/test_arbiter_blind.py` |
| Review portal | Done | `frontend/src/pages/AgentQueue.tsx`, `AgentDetail.tsx`, `routers/review.py` |
| Evaluation dashboard | Done: headline tiles, confusion matrices, score histogram, errors per stage, perturbations, dev vs test | `frontend/src/pages/AgentEval.tsx`, `eval/results.json` |
| Evaluation with protocol and numbers | Done: 100-case bench with a frozen test split, perturbations, live run; the LLM judge has no verdict yet (quota) | section 12, `eval/report.md` |
| No personal data or secrets in repo | `.env` is git-ignored; gitleaks pre-commit hook; VehiDE overlay redacted before upload | `.gitignore`, `.pre-commit-config.yaml`, `image_agent.redact_vehide` |

Level reached (BRIEF.md):

- **Base**: fully met.
- **Intermediate**: fully met.
- **Advanced**: partly met.
  - Met: multimodal chain (no audio), parallel specialists, blind arbiter, review portal.
  - Not fully met: no audio; the comparative judge has not run.

---

## 2. Architecture

### Services (`docker-compose.yml`)

| Container | Built from | Port | Role |
|---|---|---|---|
| `reverse-proxy` | `reverse-proxy/Dockerfile` (nginx 1.27-alpine) | **published** `${HTTP_PORT:-80}:80` | Only public entry point. `/api/*`, `/docs`, `/redoc`, `/openapi.json` go to the backend; everything else goes to the frontend. For SSE: `proxy_buffering off`, `proxy_read_timeout 1h`. Sets `client_max_body_size 35m` and the `nosniff`, `X-Frame-Options DENY` and `no-referrer` headers |
| `frontend` | `frontend/Dockerfile` (node 22 build → nginx) | internal 3000 | Static Vite build, SPA fallback (`frontend/nginx.conf`) |
| `backend` | `backend/Dockerfile` (python 3.11-slim + libcairo2, non-root uid 10001) | internal 8000 | FastAPI app plus the in-process async pipeline. Healthcheck on `/api/health` |

Storage:

- SQLite in the `appdata` volume (`/data/vericlaim.db`), with uploads in `/data/uploads` and the LLM cache in `/data/llm-cache`.
- `./database` is mounted read-only at `/app/database`, and `./eval` read-only at `/app/eval`.
- In local dev (`make dev`), everything lives under `database/storage/`.

There is no queue, vector DB, model container, Supabase or Langfuse.

External APIs (live mode only, through LiteLLM): Google Gemini and OpenAI (section 8).

Protocols:

- **REST** (JSON; multipart for upload).
- **SSE** for pipeline progress (`GET /api/claims/{id}/events`). Events are stored in the DB first, so late clients get a replay.
- In dev, Vite proxies `/api` to `:8000` (`frontend/vite.config.ts`).

```text
 Browser (React SPA)
   │  http://localhost  (HTTP_PORT)
   ▼
┌───────────────────── reverse-proxy (nginx :80) ─────────────────────┐
│  /api/*, /docs, /openapi.json ─────────────┐   everything else ─────┼──▶ frontend (nginx :3000, static build)
└────────────────────────────────────────────┼────────────────────────┘
                                             ▼
                         backend (FastAPI :8000, 1 uvicorn process)
   POST /api/claims ─▶ BodyLimit ─▶ rate limit ─▶ form checks ─▶ security.validate_file ─▶ Storage
                                        │ 202 {claim_id}      BackgroundTask
                                        ▼
   orchestrator.run_pipeline (static graph, code)
     1 reading_claim        intake.run (+ TEXT_MODEL yes/no if unsure) → form_agent
     2 analyzing_photos     gather(image_agent [VISION], doc_agent [regex → DOC_MODEL])
                            → doc_agent again on photos of estimates
     3 checking_policy      normalize.resolve_policy → policy_agent → history_agent (uploads only)
     4 verifying_consistency consistency.audit → fraud.aggregate → rag.retrieve [EMBED]
     5 preparing_result     arbiter.decide (blind) → validator → letter.write_explanation [TEXT, ≤2 tries]
                            → letter.build_letter
        │ every step/evidence/error/decision/done event
        ▼
   EventBus (infra/events.py) ──▶ SQLite `events` table ──▶ GET /api/claims/{id}/events (SSE)
   SQLite: claims, events, llm_calls (infra/db.py)     LLM gateway → LiteLLM → Gemini / OpenAI
```

### Folder tree (important files)

```text
Makefile                         demo / dev / logs / down / fclean / test / lint / eval / judge / eval-fraud-hard / fixtures / data / reset
docker-compose.yml               3 containers, appdata volume
.env.example                     config keys (no secrets), model names, thresholds
backend/
  Dockerfile, requirements.txt, requirements-dev.txt, pyproject.toml (pytest + ruff config)
  app/main.py                    app factory, BodyLimit middleware, CORS, error handler, routers
  app/config.py                  Settings (pydantic-settings, reads .env); thresholds and limits
  app/orchestrator.py            static 5-step graph, status priority, events, metrics
  app/normalize.py               loads claims.json / policies.json / sample-claim; policy lookup; sample menu titles
  app/agents/intake.py           attachments present?, file status → errors, out-of-domain rule (+ LLM if unsure)
  app/agents/form_agent.py       form → ev-form-* (deterministic), declared severity keywords
  app/agents/image_agent.py      VISION_MODEL per image → ev-image-NN; detects photos of documents; VehiDE few-shot
  app/agents/doc_agent.py        estimate → ev-pdf-*: regex first, then DOC_MODEL (text, scanned PDF, photo)
  app/agents/policy_agent.py     policy → ev-policy-coverage / -deductible / -validity (dates compared in code)
  app/agents/history_agent.py    prior uploaded claims on same policy (12 months) → ev-history-prior-claims
  app/agents/fewshot/vehide_examples.json  4 VehiDE TRAIN images + labels (few-shot, off by default)
  app/reasoning/consistency.py   deterministic cross-checks → Consistency + Findings
  app/reasoning/fraud.py         coverage gate, missing-evidence gate, noisy-OR score
  app/reasoning/rag.py           contract split, BM25 + embeddings, rule candidates, retrieve()
  app/reasoning/arbiter.py       blind deterministic decision rules
  app/reasoning/validator.py     3-level citation validator (decision + free text)
  app/reasoning/letter.py        LLM explanation (validated, regenerate once) + fixed letter template EN/FR
  app/domain/*.py                Pydantic models (claim, decision, events, evidence, policy, vocab)
  app/infra/llm_gateway.py       LiveLLM (LiteLLM) / MockLLM, semaphore, disk cache, retries, call records
  app/infra/security.py          upload allowlist, magic bytes, SVG sanitising → PNG, raster re-encode, PDF checks
  app/infra/db.py                SQLAlchemy async Core: claims, events, llm_calls
  app/infra/events.py            DB-backed pub/sub for SSE
  app/infra/storage.py           uploads/<claim_id>/<file_id><ext>, path containment
  app/routers/                   uploads, claims, events, review, samples, metrics
  scripts/eval_official.py       4 official cases vs expected-results.json → docs/results/*.json
  scripts/export_fixtures.py     frontend fixtures from the real pipeline (mock)
  scripts/pick_fewshot.py        picks VehiDE train few-shot examples (see section 16: stale output path)
  tests/                         80 pytest tests (section 13)
frontend/
  src/App.tsx                    routes
  src/api/client.ts, types.ts, useClaimEvents.ts   REST client, TS mirror of domain models, SSE hook
  src/pages/*.tsx                NewClaim, Processing, Result, ClaimHistory, AgentQueue, AgentDetail, AgentEval
  src/components/*.tsx           ClaimResult, CitationDrawer, CameraCapture, Layout, ui, Illustrations
  src/fixtures/*.json            pipeline outputs + event sequences for the 5 samples (mock)
reverse-proxy/nginx.conf         routing + SSE settings
database/
  contracts/evidence-store.schema.json      kit EvidenceStore JSON schema
  sample-claim/                  CLM-DEMO-001 (French, 3 SVG photos, estimate .txt, embedded policy)
  synthetic-dataset/             claims.json (4), policies.json (4), contracts/auto-policy-synthetic.md (C-01..C-05), expected-results.json
  vehide/                        README (images + annotations downloaded locally, git-ignored)
docs/                            kit docs, ARCHITECTURE_PLAN.md, API_CONTRACT.md, LIVE_CHECK.md, results/, design/
eval/                            EMPTY (no bench, no report)
scripts/download_data.sh         Kaggle download of VehiDE (+ optional fraud CSV)
```

---

## 3. End-to-end flow of one claim

Example: the kit demo claim **CLM-DEMO-001**, run on 2026-12-10 in **mock mode** (`POST /api/samples/CLM-DEMO-001/run`).
A sample run goes through the same validation as an upload (`routers/samples.py` calls `validate_file`).

1. **Upload** (`routers/uploads.py`): multipart form + files. Checks, in order, are in section 9. Any security failure
   rejects the whole request and stores nothing. On success: `202 {claim_id, files[]}`. The claim ID has the form
   `VC-YYYYMMDD-XXXXXX`, and the pipeline starts as a FastAPI `BackgroundTask`.
2. **SVG → PNG** (`security.sanitize_svg` + `svg_to_png`): the SVG is parsed with defusedxml and checked against an
   allowlist. It is then rendered by CairoSVG (`unsafe=False`, longest side capped at 4096 px), and **only the PNG is stored and
   served**. The SVG `<title>/<desc>/<text>` content is kept as `mock_hint`, which **only the mock vision stub
   reads**. Rasters are re-encoded, which drops EXIF.
3. **Step 1 `reading_claim`**:
   - `intake.run` checks that there are attachments, turns file statuses into errors and runs the out-of-domain
     keyword rule. TEXT_MODEL is asked yes/no only if the rule is unsure.
   - `form_agent.run` then writes `ev-form-*`.
4. **Step 2 `analyzing_photos`**:
   - `asyncio.gather(image_agent.run, doc_agent.run)` runs the two agents **in parallel**. Inside the image agent, all
     images are also read in parallel (bounded by the LLM semaphore of 3).
   - Images the vision model flags `is_document` go back to `doc_agent` as photos (visual read).
   - If there are files but no document and no document photo, it adds `invalid_input`: "no repair estimate (C-03)".
5. **Step 3 `checking_policy`**:
   - `resolve_policy` looks in `policies.json`, then in the policy embedded in the claim file. Here it uses the
     embedded one and records a normalisation note.
   - `policy_agent` writes `ev-policy-*`.
   - `history_agent` runs only for `source=upload`.
6. **Step 4 `verifying_consistency`**, in sequence:
   - `consistency.audit` (rules) runs first.
   - The coverage gate is computed.
   - `fraud.aggregate` produces the score.
   - `rag.retrieve` selects the clauses.
7. **Step 5 `preparing_result`**:
   - The store is re-validated through Pydantic, then `arbiter.decide` runs on (store, clauses) only.
   - `validator.validate_decision` checks the decision. If it fails, the output is kept as a rejection, the status
     becomes `citation_invalid` and the claim goes to human review.
   - `letter.write_explanation` asks the LLM for the paragraph, which is validated. One regeneration is allowed; if
     that also fails, the template is used, the status becomes `citation_invalid` and the claim goes to human review.
   - `letter.build_letter` assembles the letter.
8. **Finish** (always runs):
   - The worst status is computed, metrics are gathered (latency, cost and calls from `llm_calls`) and the claim is saved.
   - Then `decision` and `done` events are published. `done` is published in a `finally` block, so it is always sent.

A step that raises is marked `failed`, its error is recorded and the graph continues.

### Actual SSE sequence (CLM-DEMO-001, mock, 2026-12-10)

The stream begins with `retry: 3000`. The `evidence` data is shortened here.

```text
id 1  step      reading_claim running   "We're checking the information you provided."
id 2  evidence  ev-form-incident-date   "The declared incident date is 2026-11-17."
id 3  evidence  ev-form-incident-type   "The declared incident type is collision."
id 4  evidence  ev-form-description     "Claimant description: \"Choc lateral gauche ...\" (declared severity: moderate)."
id 5  evidence  ev-form-claimed-amount  "The claimed amount is 1850 EUR."
id 6  evidence  ev-form-declared-at     "The claim was declared on 2026-11-18."
id 7  step      reading_claim done      "Claim information read."
id 8  step      analyzing_photos running
id 9  evidence  ev-image-01             "The photo shows moderate damage on the front left door."  (conf 0.9)
id 10 evidence  ev-image-02             "The photo shows no visible damage on the front bumper."   (conf 0.86)
id 11 evidence  ev-image-03             "The photo shows no visible damage on the rear."           (conf 0.86)
id 12 evidence  ev-pdf-estimate-amount  "The repair estimate states a total of 1850 EUR."  (method regex, conf 0.99)
id 13 evidence  ev-pdf-estimate-date    "The repair estimate is dated 2026-11-18."
id 14 evidence  ev-pdf-estimate-reference "The repair estimate reference is dev-001."
id 15 evidence  ev-pdf-estimate-zone    "The estimate covers: aile avant gauche et portiere avant gauche."
id 16 step      analyzing_photos done   "3 photo(s) and 1 estimate(s) analysed."
id 17 step      checking_policy running
id 18 evidence  ev-policy-coverage      "Policy POL-SYN-001 covers: collision_damage."
id 19 evidence  ev-policy-deductible    "The policy deductible is 300 EUR."
id 20 evidence  ev-policy-validity      "...gives no policy dates; validity is assumed." (conf 0.75)
id 21 step      checking_policy done    "Policy checked."
id 22 step      verifying_consistency running
id 23 step      verifying_consistency done "Consistency: consistent."
id 24 step      preparing_result running
id 25 step      preparing_result done   "Your result is ready."
id 26 decision  {"decision":"covered","route":"automatic","risk_level":"low","fraud_score":0.12,"eligible_amount_eur":1550.0,"confidence":0.75}
id 27 done      {"claim_id":"VC-20261210-293E55","status":"ok","decision":"covered","route":"automatic"}
```

Wire format of one event:

```text
id: 26
event: decision
data: {"decision": "covered", "route": "automatic", "risk_level": "low", "fraud_score": 0.12, "eligible_amount_eur": 1550.0, "confidence": 0.75, "ts": "2026-12-10T10:34:59.341Z"}
```

### Final decision JSON (CLM-DEMO-001, mock; the `values` arrays are shortened)

```json
{
  "decision": "covered",
  "route": "automatic",
  "reasons": [
    {"code": "coverage_active", "text": "Collision damage is covered and the incident date is inside the policy period.",
     "citations": ["ev-form-incident-type", "ev-form-incident-date", "ev-policy-coverage", "ev-policy-validity", "C-01"],
     "values": [{"field": "incident_type", "value": "collision", "evidence_id": "ev-form-incident-type"}, "..."]},
    {"code": "damage_consistent", "text": "The photos show damage consistent with the declared event.",
     "citations": ["ev-image-01", "ev-form-description", "C-01"],
     "values": [{"field": "damage", "value": true, "evidence_id": "ev-image-01"}]},
    {"code": "deductible_applied", "text": "Eligible amount = estimate 1850 EUR - deductible 300 EUR = 1550 EUR.",
     "citations": ["ev-pdf-estimate-amount", "ev-policy-deductible", "C-05"],
     "values": [{"field": "amount_eur", "value": 1850.0, "evidence_id": "ev-pdf-estimate-amount"},
                {"field": "deductible_eur", "value": 300.0, "evidence_id": "ev-policy-deductible"}]}
  ],
  "citations": ["ev-form-incident-type", "ev-form-incident-date", "ev-policy-coverage", "ev-policy-validity", "C-01",
                "ev-image-01", "ev-form-description", "ev-pdf-estimate-amount", "ev-policy-deductible", "C-05"],
  "confidence": 0.75,
  "eligible_amount_eur": 1550.0,
  "needs_human_review": false,
  "explanation": "Collision damage is covered ... [ev-form-incident-type, ...] ... = 1550 EUR. [ev-pdf-estimate-amount, ev-policy-deductible, C-05]",
  "explanation_source": "llm",
  "regenerations": 0
}
```

Other facts from this run:

- `status: ok`. Fraud score 0.12 (low, no signals). Consistency `consistent`.
- Clauses retrieved: C-01 (0.728, rule+rag) and C-05 (0.784, rule+rag).
- 5 LLM-gateway calls (all mock), latency 66 ms, cost $0.
- The confidence of 0.75 comes from `ev-policy-validity`. The embedded policy has no dates, so validity is assumed with confidence 0.75.

In mock mode, `explanation_source` is `"llm"`, but the mock text model just returns the arbiter's template text.

### Other samples (same mock run)

| Sample | Status | Decision / route | Eligible | Conf. | Risk (score) | Signals | Clauses cited |
|---|---|---|---|---|---|---|---|
| CLM-SYN-001 | ok | covered / automatic | 1550 | 0.90 | low (0.12) | none | C-01, C-05 |
| CLM-SYN-002 | invalid_input | undetermined / human_review | null | 0.50 | unknown (0.12) | none | C-03 |
| CLM-SYN-003 | needs_human_review | undetermined / fraud_review | null | 0.60 | high (0.7712) | estimate_before_incident, amount_mismatch, severity_amount_mismatch | C-01, C-04 |
| CLM-SYN-004 | ok | not_covered / automatic | 0 | 0.95 | low (0.12, coverage gate) | none | C-02 |

### What each frontend page shows

Design v2 (`docs/design/v2/`, mockups and before/after screenshots compared in `COMPARE.md`). Tokens in
`frontend/src/design/tokens.css`, shared parts in `frontend/src/design/` (PageHero with the car, Stepper, CheckRow,
AmountBreakdown, SourceCard, FindingCard, banners, buttons), font Plus Jakarta Sans (self-hosted).

- `/claim/new` (`NewClaim.tsx`): one card with two steps and a side panel.
  - Step 1 "Your Documents": drag and drop, browse, "Take a photo" (camera via `getUserMedia` on desktop,
    `capture="environment"` on mobile), the accepted formats (JPG, PNG, WEBP, SVG / PDF, TXT, 10 MB), the file list,
    and one demo chip per `GET /api/samples` entry.
  - "Continue" leads to step 2 "What Happened": policy ID (hint POL-SYN-AUTO-001 to 004), date, type, amount,
    description and letter language. "Submit claim" does an XHR upload with progress, then goes to Processing.
- `/claim/:id/processing` (`Processing.tsx`):
  - A 5-step stepper fed by `useClaimEvents` (SSE; after 3 connection failures it polls every 3 s).
  - Live finding cards under the selected step, from evidence events (`lib/findings.ts`): photo + zone + severity,
    estimate amount + date, policy coverage / validity / deductible, cross-check, result. Done steps can be clicked.
  - Real elapsed time; Claim Overview (claim number + copy, incident date and type). "View Details" opens the result
    once done (no automatic redirect).
- `/claim/:id` (`Result.tsx` → `ClaimResult.tsx`):
  - Title and decision banner from `decision` + `route` (green covered, slate not covered, amber review).
  - "The amount, explained": estimate, deductible and payout from the arbiter's `deductible_applied` values and
    `eligible_amount_eur` (EUR 0 if not covered, "Not decided yet" in review). Download PDF (letter), Policy T&C
    (cited clauses verbatim).
  - "How we decided": five checks built from the arbiter reason codes and the consistency status
    (`lib/decided.ts`, mirrors `backend/app/report.py`). The list stops at the check that decided the outcome; each
    source chip opens the evidence or clause.
  - "What we looked at" (the claim's photo and estimate, the VeriClaim Mutual policy, verified sources), "Need help?"
    (static demo dialog), Download Full Report (`report.pdf`), View My Claims. The letter and timeline are below.
- `/claims`: card list from `GET /api/claims` (status colour and label, amount, View).
- `/how-it-works`: the flow, the 5 steps, the four guarantees, a note that all data is synthetic.
- `/agent/:id`: everything, including raw status, errors, rejections and raw JSON, plus "What the client sees" below.

---

## 4. Agents and reasoning modules

| Name | File | Input | Output (evidence IDs) | Deterministic / LLM | Model (live, from `.env`) |
|---|---|---|---|---|---|
| Upload security | `infra/security.py` | raw bytes + filename | `ValidatedFile` (status ok/low_quality) or rejection | Deterministic | – |
| Intake | `agents/intake.py` | ClaimInput | errors only (`invalid_input`, file statuses, `out_of_domain`, `needs_human_review`) | Rule; **LLM only if the keyword rule is unsure** (yes/no) | `TEXT_MODEL` gemini/gemini-3.5-flash-lite |
| FormAgent | `agents/form_agent.py` | ClaimForm | `ev-form-incident-date`, `-incident-type`, `-description` (with `declared_severity`), `-claimed-amount`, `-declared-at` | Deterministic | – |
| ImageAgent | `agents/image_agent.py` | image files (PNG/JPEG) | `ev-image-01`, `-02`, … one per vehicle image, including "no damage" ones. Attributes: `is_vehicle`, `damage`, `zone`, `severity`, `few_shot`, `model`. Document photos are handed to the DocAgent instead | **LLM** (JSON schema `ImageReading`, Pydantic-validated) | `VISION_MODEL` gemini/gemini-3.5-flash-lite (free tier); `VISION_REASONING` |
| DocAgent | `agents/doc_agent.py` | `.txt`/PDF, or photos of estimates | `ev-pdf-estimate-amount`, `-estimate-date`, `-estimate-reference`, `-estimate-zone` (second document: `ev-pdf-02-…`). Attribute `method`: `regex`, `llm`, `llm-ocr` or `llm-ocr-photo` | **Regex first** (line-anchored labels). **LLM only if** no labelled total, scanned PDF (< 20 chars of text) or document photo | `DOC_MODEL` gemini/gemini-3.5-flash-lite (free tier) |
| PolicyAgent | `agents/policy_agent.py` | form + Policy | `ev-policy-coverage`, `ev-policy-deductible`, `ev-policy-validity` | Deterministic | – |
| History | `agents/history_agent.py` (query in `infra/db.py:prior_claims`) | policy_id, other **uploaded** claims in the last 365 days | `ev-history-prior-claims` (source_type `history`) | Deterministic | – |
| ConsistencyAuditor | `reasoning/consistency.py` | EvidenceStore | `consistency {status, issues}` + Findings | Deterministic | – |
| FraudAggregator | `reasoning/fraud.py` | EvidenceStore + Findings + gates | `fraud {score, signals, risk_level, signal_details, note}` | Deterministic | – |
| Contract RAG | `reasoning/rag.py` | EvidenceStore + contract | `clauses[]` (verbatim, with `score`, `selected_by`) | Rule + BM25 (deterministic) + **embeddings** | `EMBED_MODEL` gemini/gemini-embedding-001 (no fallback; BM25 only if it fails) |
| Arbiter | `reasoning/arbiter.py` | validated EvidenceStore + clauses + `min_confidence_auto` | `Decision` (reasons with citations and values, eligible amount, confidence, route) | **Deterministic**, blind | – |
| CitationValidator | `reasoning/validator.py` | Decision / text + store + clause IDs | list of errors (never fixes anything) | Deterministic | – |
| Explanation writer | `reasoning/letter.py:write_explanation` | Decision + cited evidence claims | one paragraph (≤ 110 words) | **LLM**, validated, ≤ 2 attempts; template fallback | `TEXT_MODEL` gemini-3.5-flash-lite (free tier; gpt-6-luna recommended with a paid tier) |
| Letter builder | `reasoning/letter.py:build_letter` | decision + paragraph + form | `Letter` (EN/FR text); PDF via reportlab in `routers/claims.py` | Deterministic template | – |

---

## 5. Decision logic

### Coverage gate (`orchestrator.py` step 4, `fraud.py`)

`gate = policy found AND (incident_type == mechanical_failure OR the coverage needed for the incident type is not in the policy OR ev-policy-validity.valid_on_incident_date is False)`.

Incident type to coverage (`domain/vocab.py`): collision → `collision_damage`, theft → `theft`, glass → `glass`.

When the gate is true, there is no payout, so there is no risk scoring. Fraud becomes score 0.12, risk `low`, no
signals, with a note. Anomalies stay visible in `consistency.issues` (see CLM-SYN-004).

### Fraud signals (`reasoning/fraud.py`, findings from `reasoning/consistency.py`)

| Signal | Weight | Fires when |
|---|---|---|
| `declared_before_incident` | 0.60 | `ev-form-declared-at` < incident date |
| `estimate_before_incident` | 0.50 | `ev-pdf-estimate-date` < incident date |
| `amount_mismatch` | 0.35 | max/min of (claimed, estimate) > 1.5 **and claimed > estimate**. If the claimed amount is lower, it is only a consistency issue |
| `severity_amount_mismatch` | 0.20 | claimed amount > hand-set cap for the worst observed photo severity (none 500, minor 1500, moderate 5000, severe ∞ EUR; `vocab.SEVERITY_MAX_AMOUNT`) |
| `prior_claims_same_policy` | 0.15 | ≥ 1 other uploaded claim on the same policy in 365 days |

Formula (noisy-OR): `score = 1 − (1 − 0.12) · Π(1 − wᵢ)`, rounded to 4 decimals.

Example, SYN-003: `1 − 0.88·0.5·0.65·0.8` = **0.7712**.

Gates are applied in order:

1. Coverage gate → `low`, score 0.12.
2. No `ev-pdf-estimate-amount` → `unknown`, score 0.12. "Missing evidence is not a risk indicator (C-03)."
3. Otherwise thresholds apply:
   - score < `FRAUD_MEDIUM_THRESHOLD` (0.35) → low
   - score ≤ `FRAUD_HIGH_THRESHOLD` (0.60) → medium
   - higher → high

Consistency findings that are **not** fraud signals:

- **Hard** (status `inconsistent`): `outside_policy_period`, and `amount_mismatch` when claimed ≤ estimate.
- **Soft** (status `ambiguous`): `irrelevant_images`, `no_visible_damage`, `zone_mismatch`, `estimate_type_mismatch`, `missing_estimate`.

### Arbiter rules, in order (`reasoning/arbiter.py:decide`)

| # | Condition | Decision / route | Confidence | Clause |
|---|---|---|---|---|
| 1 | error `out_of_domain` | undetermined / human_review | 0.5 | C-03 |
| 1b | no `ev-policy-coverage` (policy not found) | undetermined / human_review | 0.4 | C-03 |
| 2a | incident type `mechanical_failure` | not_covered / automatic if conf ≥ 0.70, else human_review; eligible 0 | min(conf type, conf coverage)·0.95 | C-02 |
| 2b | incident type is not `collision` (theft, glass, other) | undetermined / human_review ("no clause for type") | 0.5 | C-03 |
| 2c | `collision_damage` not in coverage | not_covered / automatic, eligible 0 | 0.95 | C-01 |
| 2d | incident date outside policy period | not_covered / **human_review** (could be a typo), eligible 0 | 0.9 | C-01 |
| 3 | no `ev-pdf-estimate-amount` | undetermined / human_review (+ "no visible damage" reason if the photos show none) | 0.5 | C-03 |
| 4a | risk `high` | undetermined / **fraud_review** | 0.6 | C-01 + C-04 |
| 4b | risk `medium` | undetermined / human_review | 0.6 | C-01 + C-04 |
| 4c | consistency `inconsistent` | undetermined / human_review | 0.6 | C-01 + C-04 |
| 4d | consistency `ambiguous` | undetermined / human_review | 0.6 | C-01 |
| 5 | otherwise | **covered**; eligible = max(0, estimate − deductible), computed in code | see below | C-01 (+ C-05) |

Confidence on the covered path is the minimum of these confidences: `ev-pdf-estimate-amount`, `ev-policy-validity`,
`ev-form-incident-type`, and the most confident damaged image. The route is `automatic` only if confidence ≥
`MIN_CONFIDENCE_AUTO` (0.70) **and** there is no error with code `extraction_failed`, `low_quality`,
`needs_human_review` or `invalid_input`. Otherwise it is `human_review`, with an `extraction_issue` reason (C-03).

The validator overrides everything:

- If the arbiter's decision fails validation, it is replaced by undetermined / human_review, confidence 0, status `citation_invalid`.
- If the LLM explanation fails twice, the decision is kept, but the route becomes human_review and the status `citation_invalid`.

### Routing summary

- `automatic`: clean covered claims, mechanical-failure exclusions and missing-coverage denials.
- `fraud_review`: risk high only.
- `human_review`: everything else.

### Error states (`domain/evidence.py` ErrorCode → `orchestrator.ERROR_TO_STATUS`)

The claim `status` is the worst state reached, in this priority: `citation_invalid` > `invalid_input` >
`extraction_failed` > `low_quality` > `needs_human_review` > `ok`. Any non-automatic route adds `needs_human_review`.

| Code | When it happens |
|---|---|
| `invalid_input` | no attachments; files present but no estimate and no estimate photo; policy not found; `out_of_domain` (which maps to `invalid_input`) |
| `low_quality` | image < 32 px or undecodable; PDF unreadable or 0 pages; `.txt` < 20 characters; scanned PDF that the LLM cannot read; document photo whose amount cannot be read |
| `extraction_failed` | vision call failed or gave invalid JSON 3 times; DocAgent LLM found no amount; any unexpected exception inside a step |
| `citation_invalid` | arbiter decision fails the validator; or the LLM explanation fails the validator twice |
| `needs_human_review` | several different labelled totals in one estimate; out-of-domain check unsure and text model down; any non-automatic route |
| `llm_unavailable` (error code) | provider **and** fallback both down for a photo, a document or the domain check; the claim **status** is `extraction_failed` (kit state) and the claim goes to human review (`docs/DECISIONS.md`) |

Upload-time rejections (HTTP 4xx) are not pipeline states. See section 9.

---

## 6. Traceability

### EvidenceStore schema

The models are in `backend/app/domain/evidence.py`. They keep every required field and enum of
`database/contracts/evidence-store.schema.json` and add these extensions:

- Evidence: `agent`, `file_id`, `mock`, `status`.
- `source_type` adds `history` (the kit enum is form/image/pdf/audio/contract).
- `fraud` adds `risk_level`, `signal_details[]` (`signal_id`, `weight`, `description`, `evidence_ids`) and `note`.
- The store adds `status`, `errors[]` (`PipelineError`) and `rejections[]` (`Rejection`: stage, attempt, output, errors, ts).

`tests/test_cases.py::test_evidence_store_matches_kit_schema` validates the 5 sample stores against the kit schema
with `jsonschema` and passes. A store with `ev-history-prior-claims` would **fail** the kit schema because of the
`history` source type; no sample has one.

### Evidence ID format

The pattern is `^ev-[a-z0-9-]+$`, enforced by Pydantic. IDs are stable per agent:

- `ev-form-*`
- `ev-policy-*`
- `ev-image-NN`
- `ev-pdf-estimate-*` (and `ev-pdf-NN-estimate-*` for extra documents)
- `ev-history-prior-claims`

Clause IDs follow `^C-\d{2}$` and come from `## Clause C-xx - Title` headings in the contract. The two ID spaces are separate.

### 3-level citation validator (`reasoning/validator.py`)

- **Level 1 (exists)**: every `ev-…` is in the store, every `C-..` is in the contract, nothing is malformed.
- **Level 2 (attached)**:
  - every decision citation belongs to a reason
  - the decision has at least one reason
  - every reason has at least one citation, and at least one contract clause (added 2026-12-10)
  - the decision cites at least one clause
- **Level 3 (supports)**:
  - every `ReasonValue` equals the cited evidence attribute (numbers within 0.01)
  - each reason cites a clause allowed for its code (`CLAUSE_RULES`, e.g. `deductible_applied` → C-05)
  - unknown reason codes are rejected
- **Free text (`validate_text`)**, for the LLM explanation:
  - it must contain at least one ID, and only IDs from the decision's citations
  - every EUR amount must appear in the attributes of the cited evidence, or be the computed eligible amount
  - no accusatory words (`fraud*`, `fraude*`, `frauduleu*`, `liar`, `menteur`, `criminal`, `escroc*`)
  - text of fewer than 20 characters is rejected

### Reject → regenerate flow

- **Arbiter**: if `validate_decision` returns errors, the decision goes into `rejections` (stage `arbiter`), a
  `citation_invalid` error is added, and the claim gets undetermined / human_review with the template text. The arbiter
  is deterministic, so there is no regeneration.
- **Explanation** (`letter.write_explanation`):
  1. Attempt 1 is validated. If rejected, it goes into `rejections` and the prompt is re-sent with the error list.
  2. Attempt 2 is validated. If rejected again, the template explanation is used, the status becomes `citation_invalid` and the route human_review.
  3. If the LLM is down, the template is used and the pipeline continues.
- **Structured LLM outputs** (image/doc): invalid JSON is retried up to `LLM_MAX_RETRIES` (2) more times, and each failure is kept in `rejections`.
- Rejections are shown in the agent portal ("Rejected outputs (kept visible)").

Tests: `tests/test_citations.py` (16 tests). They cover a valid explanation kept, an invented citation rejected then
regenerated once, a second failure giving `citation_invalid` + human_review, a hallucinated amount rejected,
accusatory wording rejected, LLM down giving the template, L1/L2/L3 unit cases, an arbiter monkeypatched to cite
`ev-invented-proof` being rejected and routed, and the 4 official decisions validating with 0 errors.

### How the arbiter is kept blind

- `arbiter.decide(store, clauses, *, min_confidence_auto)` receives only the Pydantic EvidenceStore (re-validated
  from a dump in `orchestrator.py`) and the clause list. It never gets file paths or bytes. `StoredFile.path` lives in `ClaimInput`, which only the agents see.
- `tests/test_arbiter_blind.py`:
  - **AST test**: the module imports nothing from `agents`, `infra`, `os`, `pathlib`, `io`, `shutil`, `builtins`,
    `importlib` or `subprocess`. It does not call `open`, `__import__`, `exec`, `eval` or `compile`, and has no `.read_text`, `.read_bytes` or `.open`.
  - **Behaviour test**, for each of the 4 official cases: run the pipeline, **delete the whole upload directory**,
    re-run `arbiter.decide`, and check that the decision, route, citations and eligible amount are identical.
  - **Signature test**: the parameters are exactly `store, clauses, min_confidence_auto`.

---

## 7. RAG (`reasoning/rag.py`)

- **Contract**: `database/synthetic-dataset/contracts/auto-policy-synthetic.md`, with 5 clauses:
  C-01 collision, C-02 mechanical exclusion, C-03 evidence requirement, C-04 fraud review, C-05 deductible.
- **Split**: section-aware regex `^## Clause (C-\d{2}) - (title)` up to the next `## `. One chunk per clause; text kept verbatim.
- **Search**:
  - BM25Okapi (`rank_bm25`) over accent-folded tokens of title + text, normalised by the max score.
  - Cosine similarity between the query embedding and each clause embedding.
  - Hybrid score = `0.5·bm25_norm + 0.5·max(cos, 0)`.
  - If embeddings fail, cos = 0 (BM25 only), and the failure is logged as a failed `rag` call.
- **Query**: built from the claims of form and policy evidence, plus consistency issues, plus fixed situation phrases
  (exclusion / missing evidence / contradictions). Truncated to 2000 characters. It contains no clause IDs.
- **Embedding model**: `EMBED_MODEL=gemini/gemini-embedding-001` in live mode (changed from OpenAI
  text-embedding-3-small after a 429 "no credits"; `docs/LIVE_CHECK.md`). Embeddings are cached in memory per process,
  keyed by SHA-256 of the text. There is no vector DB. Mock mode uses a 256-dimension hashed bag of words.
- **How clauses are chosen**:
  1. A **rule** proposes the candidates (`rule_candidates`):
     - C-02 if mechanical, C-01 if collision
     - C-03 if the estimate is missing, a file is unreadable or a model is down, the claim is out of domain, or the
       incident type has no clause
     - C-04 if there are signals or the status is inconsistent (and no gate)
     - C-05 whenever the claim can be paid: collision, no gate, estimate present, risk low, consistent (fixed
       2026-12-10: it used to require no signal at all, so a second claim on a policy ended `citation_invalid`)
     - C-03 if nothing applies
  2. Each rule clause gets its hybrid score and `selected_by = "rule+rag"` if it is in the top-3, otherwise `"rule"`.
  3. RAG may **add** a clause the rule did not propose if it is in the top-3 with a score ≥ 0.85 (`selected_by="rag"`).
     That did not happen in any of the 5 mock runs.
  4. Clauses are returned **verbatim** as `Clause{clause_id, title, text, score, selected_by}`. The UI shows them as
     "Verbatim from the policy contract".
- **No reranker** (the docx proposed `bge-reranker-v2-m3`).
- **recall@k**: `retrieve()` computes `recall_at_k` (the share of rule clauses in the top-3). It is stored per claim
  (`metrics.rag_recall_at_k`, shown on the agent page), averaged by `/api/metrics`, and measured by the bench
  (section 12).

---

## 8. LLM usage

All calls go through `infra/llm_gateway.py` (`LLMGateway`):

- `LiveLLM` uses LiteLLM `acompletion` / `aembedding`.
- `MockLLM` is a deterministic stub used for tests, CI and `LLM_MODE=mock`. It reads hints and is **not a model**.
- Model names come only from `.env` (`config.py` has empty defaults).

| Role | Used by | Primary | Fallback | Reasoning / temperature |
|---|---|---|---|---|
| vision | ImageAgent | gemini/gemini-3.5-flash-lite | the same model (one more attempt) | `VISION_REASONING` from `.env.example`; no temperature (Gemini 3.x rejects it) |
| doc | DocAgent (only when the regex fails, for scanned PDFs, or for photos) | gemini/gemini-3.5-flash-lite | the same model | same as vision |
| text | Intake yes/no (only when unsure), explanation paragraph | gemini/gemini-3.5-flash-lite | the same model | `TEXT_REASONING` empty (not sent), no temperature |

Free tier (2026-12-10): every role on flash-lite, the model the evaluation was measured on. Recommended with a paid
tier (kept in `.env.example`): gemini-3.6-flash for vision/doc and gpt-6-luna for text, each falling back to the other
provider, `TEXT_REASONING=none` → temperature 0.
| embed | RAG | gemini/gemini-embedding-001 | none (BM25 only) | – |

Prices from `.env.example` (checked 2026-12-09), in USD per 1M tokens in/out:

- gemini-3.6-flash: $0.75/$3.75 until 2026-12-31, then $1.50/$7.50
- gpt-6-luna: $0.10/$0.50
- gemini-3.5-flash-lite: $0.30/$2.50

Gateway behaviour:

- **Fallbacks**: LiteLLM `fallbacks=[fallback]`, `num_retries=LLM_MAX_RETRIES` (2), `timeout=LLM_TIMEOUT_S` (30 s), `drop_params=True`.
- **Structured output**: `response_format` json_schema built from the Pydantic model (`strict: False`). The reply is
  stripped of code fences, validated, and retried up to 2 more times if invalid.
- **Caching** (live only):
  - On disk under `LLM_CACHE_DIR`, keyed by SHA-256 of [role, model, vision fallback, system, user, schema name, file
    hashes, image labels, attempt]. The attempt number is in the key, so a regeneration is never served from the cache.
  - The cache never expires.
  - Cached calls are recorded with `cached=true`, latency 0 and cost 0.
  - `POST /api/demo/reset` keeps the cache.
- **Concurrency**: `asyncio.Semaphore(LLM_CONCURRENCY=3)` around every non-cached completion call. Embedding calls are not inside the semaphore.
- **Pacing** (optional, `LLM_MIN_INTERVAL_S`, default 0 = off): generation calls start at most once per interval, for
  free-tier per-minute quotas. Cached answers are never delayed.
- **Logged per call** (`llm_calls` table, `LLMCallRecord`): claim_id, agent, role, provider, model (the one that
  answered), latency_ms, tokens_in, tokens_out, cost_usd (LiteLLM `completion_cost`, 0 if unknown), ok, cached, error
  (≤ 300 characters), ts. **Prompts and outputs are not logged.** Aggregates are at `GET /api/metrics`.
- **Prompt-injection hygiene**:
  - Document text is truncated to 4000 characters and wrapped in `<document>`; claim text in `<claim>`; evidence in `<evidence>`.
  - Every system prompt states that the content is data, not instructions.
  - The regex reads only line-anchored labels.
  - Tested in `test_robustness.py::test_prompt_injection_in_estimate_has_no_effect`.

**Measured cost and latency per claim (live, 2026-12-09, `docs/LIVE_CHECK.md`):**

| Case | Latency | Cost (USD) | Notes |
|---|---|---|---|
| SYN-001 | 19.7 s | 0.00123 | gemini-3.6-flash photo, gpt-6-luna explanation |
| SYN-002 | 8.8 s | 0.00030 | vision fell back to gpt-6-luna after a Gemini 503 |
| SYN-003 | 2.2 s | 0.00012 | photo from cache |
| SYN-004 | 2.2 s | 0.00006 | no photo |

- Cost range: $0.0001–$0.0012 per claim, mostly the vision call. Embedding cost is reported as $0 by LiteLLM, so it is **not counted**.
- Latency is dominated by Gemini: about 17 s per photo, up to 35 s with 503s before fallback.
- `docs/results/official-cases.json` is a later live run with all photos from the cache: 0.46–1.2 s per case, $0.
- The local DB (2 claims on 2026-12-09) shows a letter call averaging 1.3 s and an embed call averaging 0.8 s.
- No larger sample: p50/p95 over many claims is **not measured**.

---

## 9. Upload security

The order below is the order of execution. Limits are configurable in `.env`; defaults are shown.

1. **nginx** `client_max_body_size 35m` (Docker only).
2. **BodyLimit middleware** (`main.py`): for any POST, the body is read while counting, without trusting
   Content-Length. More than 31 MB (30 MB + 1 MB multipart overhead) → `413 file_too_large`, before parsing.
3. **Rate limit**: more than `UPLOAD_RATE_PER_MIN` (10) `POST /api/claims` per client IP in 60 s → `429 rate_limited`.
   In-memory, per process. Sample runs are not limited.
4. **Form**:
   - `policy_id` ≤ 64 characters; `description` 3–2000 characters (FastAPI)
   - `incident_date` ISO and not in the future; `incident_type` in the enum (Pydantic)
   - `claimed_amount_eur` 0–1,000,000; `language` fr/en, otherwise en
   - Failures → `422 validation_error`.
5. **File count** > `MAX_FILES` (10) → `413`.
6. **Streaming read** in 64 KB chunks: a file > `MAX_FILE_MB` (10) → `413` (with the file name); total > `MAX_TOTAL_MB` (30) → `413`.
7. **Per file** (`security.validate_file`):
   1. The filename is reduced to its basename and escaped for display only. It is never used on disk.
   2. Extension allowlist: `.png .jpg .jpeg .webp .svg .pdf .txt`, otherwise **415**.
   3. Empty file → 400.
   4. **Magic bytes** must match the extension (PNG signature, `FF D8 FF`, `RIFF…WEBP`, `%PDF-`, SVG starting with
      `<?xml`, `<svg` or `<!--`; `.txt` must be UTF-8 without NUL), otherwise **415**.
   5. **SVG**:
      - DTD or entity → 400.
      - defusedxml parse with `forbid_dtd/entities/external` → 400 on failure.
      - Root must be `<svg>` → 415.
      - Forbidden elements `script`, `foreignObject`, `iframe`, `embed`, `object` → 400.
      - Any `on*` attribute → 400.
      - `href` not starting with `#` → 400.
      - `url()` to anything other than a fragment, or `@import`, in a style element or attribute → 400.
      - Rendered with CairoSVG `unsafe=False`, longest side ≤ 4096 px → PNG; render failure → 400.
      - **The raw SVG is never stored or served.**
   6. **Raster**:
      - Pillow `verify()` + `load()`.
      - More than 40 MP (decompression bomb) → 400.
      - Smaller than 32 px → **low_quality** (accepted, not stored).
      - Undecodable → **low_quality**.
      - Otherwise it is downscaled to ≤ 4096 px and **re-encoded**: JPEG q90 without EXIF, or PNG. This strips metadata and polyglot payloads.
   7. **PDF**:
      - Unreadable by pypdf → **low_quality** (stored).
      - Encrypted → 400.
      - More than 20 pages → 400.
      - 0 pages → **low_quality**.
8. **All-or-nothing**: if any file is rejected, the whole request fails with nothing stored. The status is 415 if
   any rejection is 415, otherwise the first one's. `details[]` lists every bad file.
9. **Storage** (`infra/storage.py`): `uploads/<claim_id>/<random 12-hex file_id><ext>`. IDs and extensions are
   regex-checked and the path must stay under the root.
10. **Serving** (`GET …/files/{file_id}`): IDs are regex-checked, files are looked up by ID only, and the resolved path
    must be under the storage root. Headers: `X-Content-Type-Options: nosniff`, `Content-Disposition: inline`.

**Refused (4xx, nothing stored)**: wrong extension or type, magic mismatch, empty file, any dangerous SVG, encrypted PDF,
PDF over 20 pages, image over 40 MP, size/count limits, rate limit.
**Accepted as `low_quality`** (pipeline runs, ends in human review): corrupt, tiny or undecodable image; unreadable PDF; PDF with
0 pages. In the pipeline, a `.txt` shorter than 20 characters and an unreadable scanned PDF or document photo also become `low_quality`.

Tests (`backend/tests/test_uploads.py`, 20 tests):

- `test_valid_upload_converts_svg_and_runs`: the served file is a PNG with nosniff, never the raw SVG.
- `test_oversized_file_rejected`: 413, upload dir empty.
- `test_total_body_limit`.
- `test_exe_renamed_png_rejected`: 415 "does not match".
- `test_disallowed_extension`.
- `test_svg_attacks_rejected` × 7: script, onload, foreignObject, external xlink:href, XXE entity, billion-laughs, `@import`.
- `test_path_traversal_filename_is_neutralised`.
- `test_file_ids_cannot_traverse`.
- `test_corrupt_pdf_is_low_quality_not_crash`.
- `test_corrupt_png_is_low_quality`.
- `test_raster_is_reencoded_and_exif_stripped`.
- `test_txt_with_nul_bytes_rejected`.
- `test_rate_limit`.
- `test_form_validation`.

No test covers the encrypted-PDF, PDF over 20 pages or decompression-bomb branches.

---

## 10. API

Source: `backend/app/routers/*.py`. OpenAPI is at `/docs`. There is no authentication. Errors use the `ApiError` body
`{code, message, details[{file, message}]}`. CORS allows only `WEB_ORIGIN`, methods GET and POST.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/claims` | Multipart form + files → `202 {claim_id, files[]}`; starts the pipeline in the background. 400/413/415/422/429 on failure |
| GET | `/api/claims?route=&status=&source=` | List `ClaimSummary[]`, newest first (max 200); `route`/`status` accept comma lists |
| GET | `/api/claims/{claim_id}` | Full `ClaimDetail` (form, files, evidence_store, clauses, decision, letter, steps, timeline, review, metrics, normalization_notes) |
| GET | `/api/claims/{claim_id}/events` | SSE stream (replay after `Last-Event-ID` header or `?last_event_id=`, then live; ends after `done`) |
| GET | `/api/claims/{claim_id}/files/{file_id}` | Stored file bytes (PNG for images, original for documents), nosniff |
| GET | `/api/claims/{claim_id}/letter.pdf` | Letter rendered to PDF (reportlab); 409 if no letter yet |
| GET | `/api/claims/{claim_id}/report.pdf` | Full client report (decision, amount, "How we decided", evidence list, cited clauses; `app/report.py`); 409 until the analysis is done |
| POST | `/api/claims/{claim_id}/review` | `{action: approve \| override \| request_info, reviewer, comment, override_decision?, override_route?}`; 409 if not done, 422 if override has no decision. Stored next to the decision; the pipeline output is never changed; adds a `reviewed` timeline entry |
| GET | `/api/samples` | `[{sample_id, title, description}]`; the titles are neutral and never hint at the outcome |
| POST | `/api/samples/{sample_id}/run` | New claim from a kit sample (`source: "sample"`), same validation path → 202 |
| POST | `/api/demo/reset` | Deletes all claims, events, llm_calls and upload dirs; keeps the LLM cache → `{deleted: n}` |
| GET | `/api/metrics` | Per-agent calls, failures, failure rate, p50/p95 latency (non-cached), cost; claim count, latency p50/p95, mean cost; total regenerations; `citation_invalid` count |
| GET | `/api/eval/results` | Content of `eval/results.json`; **always 404 today** (file does not exist) |
| GET | `/api/health` | `{"status":"ok","llm_mode":"live"\|"mock","version":"0.1.0"}` |

SSE event types (`backend/app/domain/events.py`). The stream also sends `retry: 3000` first and `: heartbeat` every 15 s when idle.

| Event | Example `data` |
|---|---|
| `step` | `{"step":"analyzing_photos","state":"done","message":"3 photo(s) and 1 estimate(s) analysed.","ts":"2026-12-10T10:34:59.310Z"}` (state: pending/running/done/failed) |
| `evidence` | `{"evidence":{"evidence_id":"ev-pdf-estimate-amount","source_type":"pdf","source_ref":"file:1b8c8b8c8d00 (repair-estimate.txt)","claim":"The repair estimate states a total of 1850 EUR.","confidence":0.99,"attributes":{"amount_eur":1850.0,"method":"regex"},"agent":"doc_agent","file_id":"1b8c8b8c8d00","mock":false,"status":"ok"},"ts":"…"}` |
| `error` | `{"error":{"code":"invalid_input","stage":"intake","message":"Incomplete file: no repair estimate was provided (C-03).","file_id":null,"evidence_id":null},"ts":"…"}` (from CLM-SYN-002) |
| `decision` | `{"decision":"covered","route":"automatic","risk_level":"low","fraud_score":0.12,"eligible_amount_eur":1550.0,"confidence":0.75,"ts":"…"}` |
| `done` | `{"claim_id":"VC-20261210-293E55","status":"ok","decision":"covered","route":"automatic","ts":"…"}` |

---

## 11. Frontend

Stack: Vite 8, React 19, TypeScript 7, Tailwind 4, React Router 7 and lucide-react (`frontend/package.json`). There is no
Next.js. Typecheck passes (`tsc -b`, exit 0). The TS types are mirrored by hand from the Pydantic models in
`frontend/src/api/types.ts`. There are no frontend tests.

| Route | Page file | Shows | API / SSE |
|---|---|---|---|
| `/` | → redirect | – | – |
| `/claim/new` | `pages/NewClaim.tsx` | Start Your Claim: step 1 "Your Documents" (drag-drop upload, browse, camera, accepted formats, file list with remove, demo chips), step 2 "What Happened" form (client-side validation), side panel | `GET /api/samples`, `POST /api/claims` (XHR, progress), `POST /api/samples/{id}/run` |
| `/claim/:id/processing` | `pages/Processing.tsx` | Claim badge, elapsed time, 5-step stepper, live finding cards per step, Claim Overview, View Details once done | SSE `GET /api/claims/{id}/events` via `useClaimEvents` (falls back to polling `GET /api/claims/{id}` every 3 s) |
| `/claim/:id` | `pages/Result.tsx` + `components/ClaimResult.tsx` | Status title + banner, the amount explained, "How we decided" (chips → `CitationDrawer`), Policy T&C (`ClausesDrawer`), What we looked at, Need help?, letter and timeline | `GET /api/claims/{id}`, `GET …/files/{fid}`, `GET …/letter.pdf`, `GET …/report.pdf` |
| `/claims` | `pages/ClaimHistory.tsx` | Client's claim list as cards (all claims, no per-user filter: there are no users) | `GET /api/claims` |
| `/how-it-works` | `pages/HowItWorks.tsx` | Flow, 5 steps, four guarantees, synthetic-data note | – |
| `/agent` | `pages/AgentQueue.tsx` | Review queue with tabs (All / Needs review / Risk review); table with risk score and raw status; LLM mode badge; per-agent metrics; demo runner buttons; "Reset demo data" | `GET /api/claims?route=…`, `/api/metrics`, `/api/samples`, `/api/health`, `POST /api/samples/{id}/run`, `POST /api/demo/reset` |
| `/agent/:id` | `pages/AgentDetail.tsx` | Decision, risk pill (with the word "Risk"), raw status, fraud note, arbiter reasons with values, EvidenceStore table, retrieved clauses (score, selected_by), consistency issues, pipeline errors, rejected outputs, normalisation notes, raw JSON, review actions (reviewer name kept in `localStorage`), then "What the client sees" | `GET /api/claims/{id}`, `POST /api/claims/{id}/review` |
| `/agent/eval` | `pages/AgentEval.tsx` | Generic renderer for `eval/results.json`. **Today shows "No evaluation results yet"** | `GET /api/eval/results` |

Client vs agent portal: they are the same app, switched from the header nav ("Home", "My Claims", "How It Works", "Agent portal"). The client
pages never show "fraud" or raw statuses; the agent pages show everything.

Designs: `docs/design/v2/1-start.png`, `2-processing.png`, `3-result.png` (they replace the old `docs/design/1-3.png`).
Each mockup sits next to its rendered page (Playwright, 1440 / 768 / 375 px) in `docs/design/v2/COMPARE.md`, which lists
the remaining differences. Main ones: the accepted formats and demo chips are the real ones; times are measured, not
promised; the policy chip shows the real policy ID; no real insurer or car-maker mark is used.

---

## 12. Datasets and evaluation

| Dataset | Used? | How |
|---|---|---|
| `database/sample-claim` (CLM-DEMO-001) | Yes | Demo sample (French, 3 SVG photos + `.txt` estimate, embedded policy `POL-SYN-001` that is not in policies.json, so the inline policy is used with a normalisation note) |
| `database/synthetic-dataset` | Yes | 4 cases (`claims.json`), 4 policies, contract C-01..C-05 (RAG corpus), `expected-results.json` (labels used by `tests/test_cases.py` and `scripts/eval_official.py`) |
| VehiDE (Kaggle, Apache 2.0 per its page) | Downloaded locally (git-ignored) | 4 few-shot examples from the TRAIN split (`agents/fewshot/vehide_examples.json`, off by default); 4 real photos from the VALIDATION split in the bench's dev split; validation photos and damage-free crops in `eval/vision_eval.py`. Photos are redacted (overlay blacked out) and downscaled to ≤ 768 px before sending |
| Kaggle fraud CSV (Vehicle Insurance Claim Fraud Detection, CC0) | Yes, eval only | `ONLY_FRAUD=1 scripts/download_data.sh` (accepts `~/.kaggle/access_token`); `eval/fraud_tabular.py` trains a logistic regression on the features our claims provide; coefficients in `backend/app/models/fraud_tabular.json`; information only (`fraud.tabular`) |

### Evaluation bench (`eval/`)

- `eval/gen_cases.py`: 100 claims (`--n` any size) from 24 scenario templates with hand-written expected answers and
  intermediate values; no backend import (AST test). Split 60 dev / 40 test; VehiDE cases are dev-only. The test
  split's SHA-256 and the seed are in `eval/test_split.sha256` (`n=100 seed=2026`); the split is identical with or
  without VehiDE. Only 10 dev examples are committed (`eval/cases/`); `eval/labels.jsonl` is regenerated.
- `eval/run_eval.py`: each case through `POST /api/claims` (ASGI client, temp DB, live by default, `--mode mock`,
  `--split`, `--limit`, `--no-perturb`, `--no-judge`, `--judge-only`), one perturbation per test case
  (`eval/perturb.py`: delete estimate, delete photos, date outside policy, amount ×3, corrupt file, irrelevant image,
  injection), metrics (`eval/metrics.py`), `eval/results.json` + `eval/report.md` (`eval/report.py`). It refuses a
  changed test split.
- `eval/judge.py`: comparative judge (ours vs template-only explanation, random order, Wilson 95 % interval). It must
  be another provider than the writer.
- `make eval` = official cases + bench (live; `EVAL_ARGS="--mode mock"` for no keys); `make eval-gen` regenerates.

### Latest numbers (`eval/report.md`, live, 2026-12-10, models: gemini-3.5-flash-lite for every role)

| Metric | Test (40) | Dev (60) |
|---|---|---|
| Decision accuracy | 92.5 % | 96.7 % |
| Route accuracy | 92.5 % | 96.7 % |
| Invalid-citation rate | 0 % | 0 % |
| Human-review recall | 100 % | 100 % |
| Fraud-review F1 | 1.00 | 1.00 |
| Risk-level accuracy | 100 % | 100 % |
| Required clause recall | 96.2 % | 98.3 % |
| Rule clauses in top-3 (recall@3) | 87.5 % | – |
| Latency p50 / p95 | 4.0 s / 14.6 s | – |
| Cost per claim (mean) | $0.00034 | – |
| Perturbations (40): explained / usable state / routed correctly | 100 % / 100 % / 100 % | – |

- All 5 wrong answers come from one drawing ("front left door" mark on the middle panel) read as the rear door; they
  go to human review.
- Total cost of the run: $0.045. Cache hits 40 % (identical drawings and perturbations).
- Why flash-lite: the configured gemini-3.6-flash (20/day) and gpt-6-luna (50/day) free-tier quotas were used up
  (`docs/DECISIONS.md`).
- Judge: no verdict yet (OpenAI quota); inputs stored in `eval/results.json`.
- Mock mode gives 100 % on both splits: the stub reads the generator's hints.

### Other measurements

- **Official cases** (`make eval-official` → `backend/scripts/eval_official.py`): live, 2026-12-09, 4/4 pass; these
  are also development cases.
- **Live check** (`docs/LIVE_CHECK.md`, 2026-12-09): 4/4 pass with few-shot off.
- **Orchestration latency** (`eval/latency_ab.py`, dev, cached model answers): p50 494 → 486 ms, mean 502 → 447 ms
  with step 3 running during step 2; decisions unchanged.
- **Fraud-review F1 caveat**: 1.00 on 3 test positives, all with two large planted contradictions. Harder cases
  (`eval/fraud_hard.py`, 10 dev-only, near the thresholds): all 10 routed as the rules say, mock mode only.
- **LLM judge**: pending (OpenAI daily quota); `make judge`.
- **Tabular fraud model** (Kaggle, test split): PR-AUC 0.10 vs base rate 0.06, ROC-AUC 0.68; LightGBM no better.
  In the noisy-OR it lowered dev fraud-review F1 from 1.00 to 0.67, so `FRAUD_TABULAR_IN_SCORE=false`.
- **Vision on real photos** (`eval/vision_eval.py`, VehiDE validation, gemini/gemini-3.5-flash-lite, dev half of 60 + 10 +
  5): zero-shot, minimal (the shipped setting): damage recall 97 %, severity equal to the proxy 55 % (±1 level 97 %), damage-free crops read as undamaged 38 %, non-car drawings rejected 100 %. Dev winner `few-minimal` (0.757 vs 0.723); held-out half not measured
  (67/75 calls failed on the quota), so few-shot stays off.

---

## 13. Tests

`cd backend && LLM_MODE=mock pytest -q`: **119 passed** (2026-12-10). `ruff check app tests scripts ../eval` and
`npx tsc -b` are clean. All tests use the mock LLM and a temp SQLite DB; there are no live-LLM or frontend tests.

| File | Tests | Covers |
|---|---|---|
| `tests/test_uploads.py` | 24 | Upload security (section 9), encrypted PDF, > 20 pages, decompression bomb, serving |
| `tests/test_cases.py` | 20 | 4 official cases vs expected results; SYN-001..004 details; demo claim; stores vs the kit and extended schemas |
| `tests/test_citations.py` | 18 | Validator L1/L2/L3, every reason cites a clause, reject → regenerate → citation_invalid, history claim cites C-05 |
| `tests/test_robustness.py` | 16 | Out of domain, history, injection, perturbations, irrelevant image, review actions, letter, photo of an estimate |
| `tests/test_eval_bench.py` | 12 | Labelling code never imports the backend; complete labels; deterministic generator; hash refusal; hash rebuilt with and without VehiDE; metrics; end-to-end mock bench; hard fraud cases' expected scores follow the weights and thresholds |
| `tests/test_language_and_degraded.py` | 8 | French letter (mock and LLM down), `llm_unavailable`, scanned PDF, recall@k stored, call pacing |
| `tests/test_arbiter_blind.py` | 6 | AST ban; identical decision with raw files deleted (× 4); signature |
| `tests/test_sse.py` | 4 | Replay, `Last-Event-ID`, ordered live events, 404 |
| `tests/test_no_case_values.py` | 2 | No case values in `backend/app`; no answer key in `/api/samples` |
| `tests/test_fewshot.py` | 2 | Few-shot examples from TRAIN; redaction |
| `tests/test_concurrency.py` | 3 | Identical decisions with and without step concurrency; SSE order 1 → 5 kept; policy evidence after step 2 |
| `tests/test_tabular.py` | 4 | Model file metadata, bins, information only by default (kit schema still valid), opt-in signal cites `ev-risk-tabular` |

---

## 14. How to run

See `README.md` ("Run"). Prerequisites: Docker with Compose v2, `make`, `curl`; for local dev Python ≥ 3.11 (`make
install`), Node 22 and libcairo2.

### `.env` keys (names only)

- App: `APP_ENV`, `HTTP_PORT`, `PUBLIC_URL`, `WEB_ORIGIN`, `VITE_API_URL`, `DATABASE_URL`, `UPLOAD_DIR`, `DATA_DIR`,
  `MAX_FILE_MB`, `MAX_TOTAL_MB`, `MAX_FILES`, `UPLOAD_RATE_PER_MIN`.
- LLM: `LLM_MODE` (`mock` default | `live`), `LLM_CONCURRENCY`, `PIPELINE_CONCURRENCY`, `LLM_TIMEOUT_S`, `LLM_MAX_RETRIES`,
  `LLM_MIN_INTERVAL_S`, `LLM_CACHE_DIR`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `VISION_MODEL`, `VISION_FALLBACK`,
  `DOC_MODEL`, `DOC_FALLBACK`, `TEXT_MODEL`, `TEXT_FALLBACK`, `EMBED_MODEL`, `JUDGE_MODEL` (eval only),
  `IMAGE_FEWSHOT`, `VISION_REASONING`, `TEXT_REASONING`.
- Thresholds: `FRAUD_MEDIUM_THRESHOLD`, `FRAUD_HIGH_THRESHOLD`, `MIN_CONFIDENCE_AUTO`, `FRAUD_TABULAR_IN_SCORE`.
- Unused by the app: `KAGGLE_API_TOKEN` (dataset download), `LLM_API_KEY`, `LLM_MODEL`, `SUPABASE_*`, `LANGFUSE_*`.

### Commands (`Makefile`)

| Command | Does |
|---|---|
| `make demo` | Creates `.env` from `.env.example` if missing (mock mode), builds and starts the 3 containers, waits for `/api/health`, prints the URLs and the LLM mode |
| `make logs` / `make down` / `make fclean` | Logs / stop / remove this project's containers |
| `make dev`, `make api-dev`, `make web-dev` | Local dev without Docker |
| `make install` / `make test` / `make lint` | `.venv` / pytest in mock mode / ruff on app, tests, scripts and eval |
| `make eval-official` | 4 official cases → `docs/results/*.json` |
| `make eval` / `make eval-gen` | Official cases + bench (live by default, `EVAL_ARGS="--mode mock"`) / regenerate the cases |
| `make judge` | LLM judge on the 20 stored test decisions (OpenAI gpt-6-luna, another provider than the writer; paced for the free tier) |
| `make eval-fraud-hard` | 10 dev-only fraud cases next to the thresholds (`eval/fraud_hard.py`; mock by default, `ARGS="--mode live"`) |
| `make fixtures` / `make data` / `make reset` | Frontend fixtures / dataset download / `POST /api/demo/reset` |

### URLs (Docker)

`http://localhost/claim/new` (client), `/claims` (history), `/agent` (agent), `/agent/eval` (evaluation), `/docs`
(API). In dev: `http://localhost:3000/...` and `http://localhost:8000/docs`.

### Demo cases

The demo chips on `/claim/new`, the demo buttons on `/agent`, or `curl -X POST
http://localhost/api/samples/CLM-SYN-003/run`. Upload: `database/sample-claim/damage-left-side.svg` +
`repair-estimate.txt`, policy `POL-SYN-AUTO-001`, date 2026-11-17, type collision.

---

## 15. Decisions and differences from the plan

Full entries with evidence: `docs/DECISIONS.md`. Summary:

| Choice | Reason |
|---|---|
| Vite + React instead of Next.js; SQLite instead of Supabase/Postgres; 3 containers | Static SPA, no extra service, one origin |
| Cloud models only through LiteLLM | No GPU or model containers; Gemini and OpenAI back each other up |
| Deterministic orchestrator, arbiter, consistency and noisy-OR fraud score | Same input, same decision; testable blindness and citations; amounts in code |
| Keyword rule + LLM yes/no for out-of-domain | No local zero-shot classifier |
| gemini-3.5-flash-lite on every role (free tier), gemini-embedding-001 | 3.6-flash 20/day and gpt-6-luna 50/day free quotas; the evaluation was measured on flash-lite; OpenAI embeddings had no credits |
| Regex-first estimate reading | Deterministic, free, immune to prose injection |
| Mock mode by default | `make demo` works on a fresh clone without keys |
| `history` source type, `llm_unavailable` error code | Documented extensions (extended schema) |
| Tabular fraud model as information only | It lowered fraud F1 on the dev split (DECISIONS.md) |
| Bench on gemini-3.5-flash-lite | Free-tier quotas of the configured models were used up |

**Not built**: audio (voice message), YOLO-World / SAM, reranker and local embeddings, home/liability/health chains,
Supabase and Langfuse.

**Where the code differs from `docs/ARCHITECTURE_PLAN.md`**: services are `reverse-proxy` + `frontend` + `backend`
(plan: `web` + `api`); RAG runs in `verifying_consistency` (plan: `checking_policy`); no `files` table (files live in
`claims.input_json`); a history agent and a photo-of-estimate path exist that the plan does not list;
`docs/API_CONTRACT.md` names `make_fixtures.py` but the script is `export_fixtures.py` (`make fixtures`).

---

## 16. Limits and known issues

Full list: `docs/LIMITS.md`. Fixed since the first version of this file (2026-12-10): mock mode is the default; the
French letter's template paragraph is French; `llm_unavailable` is emitted; recall@k is stored and measured; the
missing tests (encrypted PDF, > 20 pages, decompression bomb, scanned PDF) exist; a decompression bomb between 1× and 2×
Pillow's limit is now rejected; `pick_fewshot.py` writes to `backend/app/...`; `eval_official.py` no longer creates
`results/`; unreadable files and history claims no longer end `citation_invalid`.

Still open: `explanation_source` reads `"llm"` in mock mode; the LLM cache key ignores the reasoning effort.

---

## 17. Demo script

`docs/DEMO.md` (in `docs/SUBMISSION.md` order, with the evaluation dashboard and the defence questions).
