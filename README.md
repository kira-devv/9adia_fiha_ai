# VeriClaim

**An AI assistant that helps insurers process car-damage claims quickly, fairly and transparently.**

> HackShield Graduate Hackathon 2026 · Data & AI Challenge
> Team **9adia fiha ai**: Asmae Alaoui, Ahmed Alaoui
> 📄 Full project report: [VeriClaim_Report_9adia_fiha_ai.pdf](VeriClaim_Report_9adia_fiha_ai.pdf)

---

## Table of contents

1. [What is VeriClaim?](#what-is-vericlaim)
2. [How it works](#how-it-works)
3. [Quick start](#quick-start)
4. [Using the app](#using-the-app)
5. [Results](#results)
6. [Project structure](#project-structure)
7. [Technical details](#technical-details)
8. [Limitations](#limitations)
9. [Datasets and licences](#datasets-and-licences)
10. [Further documentation](#further-documentation)

---

## What is VeriClaim?

When a driver has an accident, they send their insurer **photos of the damage**, a **claim form** and a
**repair estimate**. Someone then has to check that everything matches, that the policy covers the damage,
and that nothing looks suspicious. This takes time and is hard to do consistently.

VeriClaim does that first review automatically. For each claim it produces:

| Output | What it means |
|---|---|
| ✅ **A coverage decision** | `covered`, `not_covered` or `undetermined`, based on the insurance contract |
| 🔗 **Verifiable reasons** | Every reason points to the exact piece of evidence and contract clause it is based on |
| ⚠️ **A fraud-risk level** | An explained risk level; risky claims are **sent to a human**, never rejected automatically |
| ✉️ **A draft letter** | A ready-to-review reply to the customer, in French or English |

**Key principle:** the AI never makes an unchecked claim. Every fact is recorded as evidence with an ID, every
decision cites that evidence, and a validator rejects any citation that does not exist. Uncertain or risky
cases always go to a human reviewer.

> This is a hackathon prototype built on synthetic data. It is not production software.

---

## How it works

Each claim goes through five steps. Progress is streamed live to the screen.

```text
  Photos + form + estimate
            │
            ▼
 ┌──────────────────────────┐
 │ 1. Read the claim        │  Check uploaded files are safe and valid; read the form
 └────────────┬─────────────┘
              ▼
 ┌──────────────────────────┐
 │ 2. Analyse photos & docs │  AI looks at each photo (damage? where? how bad?)
 │                          │  and reads the repair estimate
 └────────────┬─────────────┘
              ▼
 ┌──────────────────────────┐
 │ 3. Check the policy      │  Is the policy valid? What does it cover? Previous claims?
 └────────────┬─────────────┘
              ▼
 ┌──────────────────────────┐
 │ 4. Verify consistency    │  Do photos, dates, amounts and damage locations agree?
 │                          │  Compute an explained fraud-risk score
 └────────────┬─────────────┘
              ▼
 ┌──────────────────────────┐
 │ 5. Prepare the result    │  Decide, validate every citation, write the explanation
 │                          │  and the customer letter
 └────────────┬─────────────┘
              ▼
   Decision + reasons + risk level + letter
   → automatic, or sent to a human reviewer
```

**AI is only used where it is needed** (reading photos, reading unusual documents, writing the explanation).
Everything that must be reliable — amounts, dates, policy rules, the fraud score and the final decision — is
done by ordinary, testable code.

---

## Quick start

### Requirements

- [Docker](https://docs.docker.com/get-docker/) with Compose v2
- `make` and `curl`

### Run the demo

```bash
make demo
```

That's it. No API keys are needed: the first run creates a `.env` file in **mock mode** (see below).

Open **http://localhost** in your browser. If port 80 is already in use, run `make demo HTTP_PORT=8080`
and open http://localhost:8080 instead.

| Command | What it does |
|---|---|
| `make demo` | Build and start the app |
| `make logs` | Show the app logs |
| `make down` | Stop the app |
| `make fclean` | Stop and remove the containers |

### Mock mode vs live mode

| | **Mock mode** (default) | **Live mode** |
|---|---|---|
| API keys | None needed | Gemini and OpenAI keys |
| Cost | Free, works offline | A fraction of a cent per claim |
| Purpose | Shows how the pipeline works | Uses real AI models |

Mock mode replaces the AI models with a predictable stand-in that reads hints from the demo files. It shows
the full workflow, but not the real quality of the models.

To switch to **live mode**, edit `.env`:

```bash
LLM_MODE=live
GEMINI_API_KEY=your-key
OPENAI_API_KEY=your-key
```

Then restart with `make down && make demo`. The agent portal shows which mode is active.

### Local development (without Docker)

Requires Python ≥ 3.11, Node 22 and libcairo2.

```bash
make install     # install dependencies
make dev         # API on http://localhost:8000, web app on http://localhost:3000
make test        # run the tests
make lint        # check code style
```

---

## Using the app

| Page | URL | Who it's for |
|---|---|---|
| Submit a claim | `/claim/new` | The customer |
| Agent portal | `/agent` | The insurance agent reviewing claims |
| Evaluation dashboard | `/agent/eval` | Anyone checking how accurate the system is |
| API documentation | `/docs` | Developers |

A guided demo script is available in [docs/DEMO.md](docs/DEMO.md).

---

## Results

We tested VeriClaim on **100 generated claims** built from 24 hand-labelled scenarios, plus the 4 official
hackathon cases. 40 claims were kept aside as a frozen test set. The numbers below come from a live run on
2026-12-10, with all roles on `gemini-3.5-flash-lite`.

| Metric | Test set | Dev set |
|---|---|---|
| Correct coverage decision | **92.5 %** | 96.7 % |
| Correctly routed (automatic vs human) | **92.5 %** | 96.7 % |
| Invalid citations | **0 %** | 0 % |
| Risky or unclear cases sent to a human | **100 %** | 100 % |
| Fraud-review F1 score | 1.00 | 1.00 |
| Deliberately altered claims handled correctly | 100 % | – |
| Time per claim (median / 95th percentile) | 4.0 s / 14.6 s | |
| Average cost per claim | **$0.00034** | |

**What went wrong:** all 5 errors come from a single generated drawing where the AI read a "front left door" as
the rear door. In every case the mismatch sent the claim to a human, so **no wrong payment was ever made**.

**Honest caveats:**
- The fraud F1 score of 1.00 is based on only 3 fraud cases in the test set, which were easy to spot. Ten
  harder borderline cases were also all routed correctly (`make eval-fraud-hard`).
- Mock-mode scores are 100 % by design and only prove the pipeline works.
- Photo analysis on 60 real damage photos (VehiDE): damage detected 97 %, severity within one level 97 %,
  non-car images rejected 100 %, but undamaged photos correctly recognised only 38 %.

Run the evaluation yourself:

```bash
make eval                         # live models (needs keys)
make eval EVAL_ARGS="--mode mock" # no keys needed
```

Full method and tables: [eval/report.md](eval/report.md).

---

## Project structure

```text
backend/     Python API (FastAPI): AI agents, decision logic, tests
frontend/    Web app (React): customer portal and agent portal
database/    Insurance contract, sample policies and claims, data schemas
eval/        Evaluation tools and latest results
docs/        Design decisions, limitations, demo script, API contract
```

The files `BRIEF.md`, `SUBMISSION.md`, `KIT_README.md`, `data/` and `contracts/` are the hackathon organisers'
kit and are kept unchanged.

---

## Technical details

<details>
<summary><strong>Architecture</strong></summary>

```text
reverse-proxy (nginx, :80, the only published port)
 ├── /api/*, /docs   → backend   FastAPI + SQLAlchemy async (SQLite) + LiteLLM gateway
 └── everything else → frontend  Vite + React SPA (static files)
```

Every model call goes through one gateway (`backend/app/infra/llm_gateway.py`): one primary and one fallback
provider per role (vision, documents, text, embeddings), JSON output validated against a schema with one retry,
a SHA-256 disk cache, and one logged row per call (model, latency, tokens, cost). Model names live only in `.env`.

</details>

<details>
<summary><strong>The five pipeline steps in detail</strong></summary>

1. **reading_claim** — upload checks (type, size, SVG sanitising, PDF limits, decompression bombs), form
   evidence, out-of-domain check.
2. **analyzing_photos** — ImageAgent (vision model per photo: vehicle? damage? zone? severity?) and DocAgent
   (repair estimate: regex first, the model only for scans and unusual layouts), run in parallel.
3. **checking_policy** — policy validity, coverage and deductible; prior claims on the same policy. Starts
   during step 2 and is published after it, so the stream stays in order.
4. **verifying_consistency** — consistency audit (amount vs estimate, dates, zones, severity), noisy-OR fraud
   score with one explained signal per contradiction, hybrid clause retrieval (rules + BM25 + embeddings).
5. **preparing_result** — the arbiter decides from the EvidenceStore and the clauses only; a 3-level validator
   checks every citation; the explanation is written (LLM, validated, or a template) and the letter is rendered.

Evidence items have IDs such as `ev-image-01` or `ev-pdf-estimate-amount`; decision reasons cite them together
with contract clause IDs (`C-01` … `C-05`). The EvidenceStore follows
`database/contracts/evidence-store.schema.json`; documented extensions are in
`evidence-store.extended.schema.json`.

</details>

<details>
<summary><strong>What is deterministic and what uses AI</strong></summary>

| Deterministic code | AI (LLM) |
|---|---|
| Upload checks, form and policy agents, claim history, estimate regex, consistency audit, fraud score, clause rules and BM25, arbiter, citation validator, amounts and dates, letter template | Reading photos; reading the estimate when the regex fails; the out-of-domain yes/no when the keyword rule is unsure; embeddings; the explanation paragraph (validated, and replaced by the template if it cites anything not allowed) |

The arbiter is "blind": it only receives the EvidenceStore and clause texts, never a raw file (verified by AST
tests and by deleting the uploads). The word "fraud" is never a finding: a risk level only routes the claim to a
human.

</details>

<details>
<summary><strong>Cost and latency</strong></summary>

- About **$0.0003 per claim** with `gemini-3.5-flash-lite` (default, free tier); $0.0001–0.0012 with the
  recommended paid setup, `gemini-3.6-flash` + `gpt-6-luna` (see [docs/LIVE_CHECK.md](docs/LIVE_CHECK.md)).
- Most of the time is spent on the photo analysis (about 7 s per new photo on flash-lite, about 17 s on
  3.6-flash under load) and the explanation (about 8 s). Re-running a cached claim is nearly free.
- Running step 3 in parallel with step 2 saves only tens of milliseconds (p50 494 → 486 ms with cached model
  answers), because step 3 makes no model call.

</details>

<details>
<summary><strong>Additional evaluation notes</strong></summary>

- **Tabular fraud model** (Kaggle data, different population): PR-AUC 0.10 vs a 0.06 base rate. Kept as
  information only, because it lowered fraud-review F1 on our dev split (1.00 → 0.67).
- **Vision** (60 VehiDE validation photos, zero-shot, the shipped setting): severity exactly matching the proxy
  label 55 %. Few-shot scored slightly higher on dev but is not yet confirmed on held-out photos, so it is off.
- The test split is frozen (`eval/test_split.sha256`) and each test case has one perturbation.
- The LLM judge (`make judge`) is pending, waiting for the OpenAI daily quota to reset.

</details>

---

## Limitations

- Synthetic data only, with a single 5-clause contract.
- Decision thresholds are set by hand.
- No user authentication; runs as a single process.
- No audio input.
- Free-tier API keys have small daily quotas (`gemini-3.6-flash`: 20 requests/day; `gpt-6-luna`: 50/day), which
  a live demo can use up.

Full list: [docs/LIMITS.md](docs/LIMITS.md).

---

## Datasets and licences

| Dataset | Licence | Used for | How to get it |
|---|---|---|---|
| **VehiDE** (vehicle damage photos) | Apache 2.0 | Few-shot examples, real photos in the dev set, vision evaluation | `make data` |
| **Vehicle Insurance Claim Fraud Detection** (Kaggle, shivamb) | CC0 | Tabular fraud model (information only) | `ONLY_FRAUD=1 scripts/download_data.sh` |
| Synthetic contract, policies and claims | Hackathon kit | Main test data | Included in `database/` |

Downloaded datasets are never committed. Kaggle credentials (`~/.kaggle/access_token`, `KAGGLE_API_TOKEN` or a
legacy `kaggle.json`) stay on your machine. Evaluation-only dependencies:
`.venv/bin/pip install -r eval/requirements.txt`.

---

## Further documentation

| Document | Contents |
|---|---|
| [VeriClaim_Report_9adia_fiha_ai.pdf](VeriClaim_Report_9adia_fiha_ai.pdf) | Full project report |
| [docs/DEMO.md](docs/DEMO.md) | Step-by-step demo script |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Design choices and the evidence behind them |
| [docs/LIMITS.md](docs/LIMITS.md) | Known limitations |
| [docs/API_CONTRACT.md](docs/API_CONTRACT.md) | API reference |
| [docs/LIVE_CHECK.md](docs/LIVE_CHECK.md) | Live model checks and costs |
| [eval/report.md](eval/report.md) | Full evaluation protocol and results |
