# Demo script (5–8 minutes)

In the order of `SUBMISSION.md` (kit, repository root) ("Format de demonstration"). Audio is not part of the demo (not built).

**Setup.** `make demo` (mock mode, no keys) or `LLM_MODE=live` with keys. Say which mode is on screen: the badge on
`/agent` and on each claim page ("Mock models (no AI calls)" in amber, "Live models" in green) shows it. With no
`.env`, `make demo` copies `.env.example`, which is mock mode. On `/agent`, press "Reset demo data" first. Have `/agent/eval` open in a second tab.

## 1. The incoming claim (≈1 min)

- `/claim/new`: show the upload area and the incident form. Open "Try a demo case" and run **CLM-SYN-001**, or upload
  `database/sample-claim/damage-left-side.svg` + `repair-estimate.txt` with policy `POL-SYN-AUTO-001`.
- Say what happens to files before any model sees them: type and size checks, SVG sanitised and converted to PNG,
  PDF page and encryption limits, decompression-bomb check.

## 2. The specialists' outputs (≈1.5 min)

- The processing page shows the 5 steps live (SSE). Then open the claim in the agent portal (`/agent/<id>`).
- ImageAgent evidence `ev-image-01`: vehicle, damage, zone, severity, and which model answered.
- DocAgent evidence `ev-pdf-estimate-*`: amount, date, zone, reference, `method: regex` (no model needed).
- Form and policy evidence: incident date and type, coverage, deductible, validity.

## 3. The EvidenceStore and its IDs (≈1 min)

- The EvidenceStore table and the raw JSON on the agent page. Every fact has an ID, a source and a confidence.
- It validates against `database/contracts/evidence-store.schema.json`; our extensions (history evidence, statuses,
  errors) are in `evidence-store.extended.schema.json` (`docs/DECISIONS.md`).

## 4. Decision, citations, fraud risk (≈1.5 min)

- Client result page of CLM-SYN-001: covered, 1 550 EUR = 1 850 − 300 deductible, computed in code. Click the `C-05`
  chip for the verbatim clause and `ev-image-01` for the photo.
- Run **CLM-SYN-003**: `fraud_review`, score 0.77 from three explained signals (estimate dated before the incident,
  claimed amount 5× the estimate, severity vs amount), each citing evidence. The client only sees "needs a review".
- Run **CLM-SYN-004**: not covered (mechanical failure, C-02); risk low because an exclusion means no payout.

## 5. A degraded case (≈1.5 min)

- Run **CLM-SYN-002** (no estimate): `invalid_input`, human review, risk `unknown`: missing evidence is never a fraud
  signal (C-03).
- Optionally upload a corrupt image (`low_quality`) or an SVG containing `<script>` (rejected with 400, nothing
  stored). Show a reviewer action (override) and the timeline entry.

## 6. Measurements (≈1 min): `/agent/eval`

- Say which split, mode and date the dashboard shows (header line).
- Headline tiles: decision and route accuracy, invalid citations 0 %, fraud-review F1, latency p95, cost per claim.
- Route confusion matrix: errors go to human review, not to a wrong payment.
- Errors per stage: the 5 wrong answers all come from one zone reading.
- Perturbations: deleted, corrupted or irrelevant files and injected instructions are explained and routed correctly.
- Dev vs test: no gap above 10 points.

## Defence questions (`SUBMISSION.md` (kit, repository root))

1. **Deterministic or probabilistic?** Code: checks, form/policy/history, estimate regex, consistency, fraud score,
   clause rules + BM25, arbiter, validator, amounts, letter template. LLM: photos, unreadable estimates, an unsure
   domain check, embeddings, the explanation paragraph (README, "Deterministic vs probabilistic").
2. **How is the arbiter kept away from raw files?** It receives only the EvidenceStore and clause texts; an AST test
   bans file access, and another test deletes the uploads and gets the identical decision
   (`backend/tests/test_arbiter_blind.py`).
3. **How is an invented citation detected?** The 3-level validator (`backend/app/reasoning/validator.py`): the ID
   exists, it is attached to a reason, and the value or clause matches the reason; every reason must cite a clause. A
   rejected explanation is regenerated once, then replaced by the template; a rejected decision becomes
   `citation_invalid` and goes to a human. Measured: 0 % invalid citations on the bench.
4. **Which cases must go to a human?** Out of domain, policy not found, no clause for the incident type, date outside
   the policy, missing or unreadable estimate, medium or high risk, contradictions, confidence below 0.70, any
   extraction error, any invalid citation (`reasoning/arbiter.py`).
5. **What was measured, and what not?** See `eval/report.md` and `docs/LIMITS.md`: synthetic claims only, labels that
   encode our routing policy, few distinct drawings, no real claims or confirmed fraud, no audio.
