# VeriClaim

Multi-agent car-insurance claim analysis: damage photos + claim form + repair estimate → a coverage decision with
verifiable citations, an explainable fraud-risk level, and a draft letter. Hackathon prototype.

**HackShield Graduate Hackathon 2026 – Data & AI Challenge (VeriClaim)** · Team **9adia fiha ai**: Asmae Alaoui, Ahmed Alaoui.
Project report (work completed and results): [VeriClaim_Report_9adia_fiha_ai.pdf](VeriClaim_Report_9adia_fiha_ai.pdf).

Prerequisites: Docker with Compose v2, `make` and `curl`. For local development without Docker: Python ≥ 3.11,
Node 22 and libcairo2.

## Run

```bash
make demo              # no .env yet? it is created from .env.example with LLM_MODE=mock (no keys needed)
```

Then open http://localhost: client `/claim/new`, agent portal `/agent`, evaluation dashboard `/agent/eval`, API docs
`/docs`. Port 80 taken? `make demo HTTP_PORT=8080`. Stop with `make down`, logs with `make logs`, remove the
containers with `make fclean`.

- **Mock mode (default)**: a deterministic stub instead of the models; no keys, no cost, works offline. It reads hints
  in the demo files, so it shows the pipeline, not model quality. The agent portal shows the active mode.
- **Live mode**: set `LLM_MODE=live`, `GEMINI_API_KEY` and `OPENAI_API_KEY` in `.env`, then `make down && make demo`.
  Free-tier keys have small daily quotas (see [Limits](#limits)).
- Local development without Docker: `make install`, then `make dev` (API on :8000 + web app on :3000).
  Tests: `make test`; lint: `make lint`; official cases: `make eval-official`.

## Architecture

```text
reverse-proxy (nginx, :80, the only published port)
 ├── /api/*, /docs  → backend   FastAPI + SQLAlchemy async (SQLite) + LiteLLM gateway
 └── everything else → frontend  Vite + React SPA (static files)
backend/   FastAPI app (agents, reasoning, routers), tests/, scripts/
frontend/  React app (client portal + agent portal)
database/  data the app reads: contract, synthetic policies and sample claims, JSON schemas;
           local storage (DB, uploads, LLM cache) is created at run time and git-ignored
eval/      evaluation bench (case generator, runner, metrics) and its latest results
docs/      API_CONTRACT, DECISIONS, LIMITS, DEMO, LIVE_CHECK, PROJECT_FACTS, results/ (official cases)
BRIEF.md, SUBMISSION.md, … data/, contracts/, KIT_README.md: the organisers' kit, kept unchanged
```

Every model call goes through one gateway (`backend/app/infra/llm_gateway.py`): one primary and one fallback
provider per role (vision, documents, text, embeddings), JSON validated against a schema with one retry, a SHA-256
disk cache, and one logged row per call (model, latency, tokens, cost). Model names live only in `.env`.

### The 5 steps of a claim (streamed live over SSE)

1. **reading_claim**: upload checks (type, size, SVG sanitising, PDF limits, decompression bombs), form evidence,
   out-of-domain check.
2. **analyzing_photos**: ImageAgent (vision model per photo: vehicle? damage? zone? severity?) and DocAgent (repair
   estimate: regex first, the model only for scans and unusual layouts) in parallel.
3. **checking_policy**: policy validity, coverage and deductible; prior claims on the same policy. This work starts
   during step 2 and is published after it, so the stream stays in order.
4. **verifying_consistency**: consistency audit (amount vs estimate, dates, zones, severity), noisy-OR fraud score
   with one explained signal per contradiction, hybrid clause retrieval (rules + BM25 + embeddings).
5. **preparing_result**: the arbiter decides from the EvidenceStore and the clauses only; a 3-level validator checks
   every citation; the explanation is written (LLM, validated, or a template) and the letter is rendered.

Every fact is an evidence item with an ID (`ev-image-01`, `ev-pdf-estimate-amount`, ...); every decision reason cites
evidence IDs and contract clause IDs (`C-01` … `C-05`). The EvidenceStore follows
`database/contracts/evidence-store.schema.json`; the documented extensions are in `evidence-store.extended.schema.json`.

### Deterministic vs probabilistic

| Deterministic code | Probabilistic (LLM) |
|---|---|
| Upload checks, form and policy agents, history, estimate regex, consistency audit, fraud score, clause rules and BM25, arbiter, citation validator, amounts and dates, letter template | Photo reading; estimate reading when the regex fails; the out-of-domain yes/no when the keyword rule is unsure; embeddings; the explanation paragraph (validated; replaced by the template if it cites anything not allowed) |

The arbiter is blind: it receives the EvidenceStore and clause texts, never a file (tested by AST and by deleting the
uploads). The word "fraud" is never a finding: a risk level routes the claim to a human.

## Evaluation

`make eval` runs the 4 official cases, then the bench: 100 generated claims from 24 hand-labelled scenarios, a frozen
40-case test split (`eval/test_split.sha256`), one perturbation per test case. `make eval EVAL_ARGS="--mode mock"`
needs no keys. Full protocol and tables: [`eval/report.md`](eval/report.md); dashboard: `/agent/eval`.

Live run of 2026-12-10, **test split** (40 cases), all roles on `gemini-3.5-flash-lite` (the configured models had
exhausted their free-tier quotas that day):

| Metric | Test | Dev |
|---|---|---|
| Decision accuracy | 92.5 % | 96.7 % |
| Route accuracy | 92.5 % | 96.7 % |
| Invalid-citation rate | 0 % | 0 % |
| Ambiguous or risky cases sent to a human (recall) | 100 % | 100 % |
| Fraud-review F1 | 1.00 | 1.00 |
| Required clauses given to the arbiter | 96.2 % | 98.3 % |
| Perturbations explained / usable state / routed correctly | 100 % / 100 % / 100 % | – |
| Latency per claim p50 / p95 | 4.0 s / 14.6 s | |
| Cost per claim (mean) | $0.00034 | |

All 5 wrong answers (3 test, 2 dev) come from one generated drawing whose "front left door" mark the model read as the
rear door: the zone check then sends the claim to human review, never to a wrong payment. Latency includes cache hits (the generator
reuses identical drawings). Mock-mode numbers are 100 % by construction and test the pipeline only.

Tabular fraud model on Kaggle data (other population, test split): PR-AUC 0.10 vs a 0.06 base rate; kept as
information only because it lowered fraud-review F1 on our dev split (1.00 → 0.67).

Vision on 60 VehiDE validation photos (dev half, gemini/gemini-3.5-flash-lite), zero-shot, minimal (the shipped setting): damage recall 97 %, severity equal to the proxy 55 % (±1 level 97 %), damage-free crops read as undamaged 38 %, non-car drawings rejected 100 %. Few-shot/minimal scored
slightly higher on dev but is not confirmed on held-out photos yet (the quota ran out), so it stays off.

Fraud-review F1 is 1.00 on only 3 test positives, all with two large planted contradictions: too easy to mean much
(see the report). Ten harder near-threshold cases (`make eval-fraud-hard`, dev only, mock mode) are all routed as the
rules say. The LLM judge is pending (`make judge`, once the OpenAI daily quota is reset).

## Cost and latency

Per claim, live: about $0.0003 with gemini-3.5-flash-lite (the default, free tier), $0.0001–0.0012 with the
setup recommended with a paid tier, gemini-3.6-flash + gpt-6-luna (`docs/LIVE_CHECK.md`). Latency is dominated by the vision call (about 7 s per new photo on flash-lite, about
17 s on 3.6-flash under load) and the explanation (about 8 s). Cached reruns are nearly free.
Running step 3 during step 2 saves only tens of milliseconds (p50 494 → 486 ms with cached model answers), because
step 3 makes no model call.

## Limits

Synthetic data only; one 5-clause contract; hand-set thresholds; no audio (not built); no authentication; single
process. Free-tier keys: gemini-3.6-flash allows 20 requests/day and gpt-6-luna 50/day, which a live demo can exhaust.
Full list: [docs/LIMITS.md](docs/LIMITS.md). Design choices and their evidence: [docs/DECISIONS.md](docs/DECISIONS.md).
Demo script: [docs/DEMO.md](docs/DEMO.md).

## Datasets and licences

- **VehiDE** (vehicle damage photos), Apache 2.0: downloaded locally by `make data`, never committed. Used for the
  few-shot examples (train split), real photos in the bench's dev split and the vision evaluation (validation split,
  `eval/vision_eval.py`).
- **Vehicle Insurance Claim Fraud Detection** (Kaggle, shivamb), CC0: `ONLY_FRAUD=1 scripts/download_data.sh`, never
  committed. Trains the tabular fraud model (`eval/fraud_tabular.py`; information only, see [docs/DECISIONS.md](docs/DECISIONS.md)).
  Evaluation-only dependencies: `.venv/bin/pip install -r eval/requirements.txt`.
- Synthetic contract, policies and sample claims from the hackathon kit (`database/`).

Kaggle credentials stay on your machine (`~/.kaggle/access_token`, `KAGGLE_API_TOKEN` or a legacy `kaggle.json`),
never in the repository.
