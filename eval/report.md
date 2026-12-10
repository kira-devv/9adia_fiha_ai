# VeriClaim evaluation report

Generated 2026-12-10T13:14:37Z from commit `f9dd9f9+dirty`, **live mode**, split `all` (100 cases). Headline numbers are on the **test** split. Machine-readable: `eval/results.json`.

## Protocol

- **Cases**: `eval/gen_cases.py` generates synthetic claims from 24 hand-written scenario templates (clean collisions EN/FR, amount ratios ×0.8/×1.2/×2/×4, estimate dated before/same day/after, missing or unreadable estimate, no photo, undamaged photo, zone mismatch, mechanical failure, missing coverage, incident before/after the policy, theft, glass, other, out-of-domain text, second claim on the same policy, prompt injection in the estimate, real VehiDE photos). Each template carries its expected answer and expected intermediate values, written by hand from the contract clauses; the generator never imports the backend (`backend/tests/test_eval_bench.py`).
- **Split**: 60 % dev (tuning) / 40 % test (frozen). Seed and size: `n=100 seed=2026`. Test split SHA-256 `0e6a5f9ba5c6c723…` (`eval/test_split.sha256`); the runner refuses a changed test split. VehiDE cases stay in dev so the test split can be rebuilt without the dataset. Only 10 dev example cases are committed (`eval/cases/`); the rest is regenerated from the seed.
- **Runner**: `eval/run_eval.py` posts every case to the real API (`POST /api/claims`, ASGI client, temp SQLite DB), reads the claim detail and the SSE stream, then one perturbation per test case.
- **Models**: `{"vision": "gemini/gemini-3.5-flash-lite", "vision_fallback": "", "doc": "gemini/gemini-3.5-flash-lite", "doc_fallback": "", "text": "gemini/gemini-3.5-flash-lite", "text_fallback": "", "embed": "gemini/gemini-embedding-001", "judge": null, "vision_reasoning": "minimal", "text_reasoning": "", "image_fewshot": false}`.
- **Run**: 462.4 s wall time, total LLM cost $0.045029 (cached calls cost $0).

## Headline

| Metric | Value |
|---|---|
| Decision accuracy | 92.5 % |
| Route accuracy | 92.5 % |
| Invalid-citation rate (target 0 %) | 0.0 % |
| Human-review recall (ambiguous/risky cases sent to a human) | 100.0 % |
| Fraud-review F1 (few, easy positives: see Fraud risk) | 1.00 |
| Risk-level accuracy | 100.0 % |
| Required clause recall (clauses given to the arbiter) | 96.2 % |
| Rule clauses in retrieval top-3 (recall@3) | 87.5 % |
| Latency p50 / p95 per claim | 4.0 s / 14.6 s |
| Cost per claim (mean) | $0.00034 |
| Judge win rate, faithfulness (ours vs template) | pending (make judge) |

## Decision and routing (test)

| Metric | Value |
|---|---|
| Decision accuracy | 92.5 % |
| Route accuracy | 92.5 % |
| Eligible amount correct (when decision correct) | 100.0 % |
| Human routing precision / recall | 86.4 % / 100.0 % |
| Automatic routing precision / recall | 100.0 % / 85.7 % |
| Abstention rate (undetermined) | 55.0 % |
| Human-review rate (got / expected) | 55.0 % / 47.5 % |
| Invalid-citation rate | 0.0 % |

| expected \ got (route) | automatic | human_review | fraud_review |
|---|---|---|---|
| **automatic** | 18 | 3 | 0 |
| **human_review** | 0 | 16 | 0 |
| **fraud_review** | 0 | 0 | 3 |

| expected \ got (decision) | covered | not_covered | undetermined |
|---|---|---|---|
| **covered** | 14 | 0 | 3 |
| **not_covered** | 0 | 4 | 0 |
| **undetermined** | 0 | 0 | 19 |

## Fraud risk (rule score, test)

Positive class: route `fraud_review`. Precision 100.0 %, recall 100.0 %, F1 1.0 (tp 3, fp 0, fn 0). Thresholds: {'fraud_medium': 0.35, 'fraud_high': 0.6, 'min_confidence_auto': 0.7}. Risk-level accuracy 100.0 %; exact signal set 100.0 %.

**Read this F1 with care.** The test split has only 3 expected fraud-review case(s), and all of them come from one template with two large planted contradictions (claimed amount ×4 and an estimate dated days before the incident). The score is code over extracted facts, so on these cases F1 mainly checks that the amounts and dates were read correctly; it says nothing about subtle or real fraud. Harder, near-threshold cases are reported separately below (dev only).

| expected \ got (risk level) | low | medium | high | unknown |
|---|---|---|---|---|
| **low** | 28 | 0 | 0 | 0 |
| **medium** | 0 | 4 | 0 | 0 |
| **high** | 0 | 0 | 3 | 0 |
| **unknown** | 0 | 0 | 0 | 5 |

Score distribution (risk not `unknown`):

| Score bin | Claims |
|---|---|
| 0.0–0.1 | 0 |
| 0.1–0.2 | 25 |
| 0.2–0.3 | 3 |
| 0.3–0.4 | 0 |
| 0.4–0.5 | 2 |
| 0.5–0.6 | 2 |
| 0.6–0.7 | 0 |
| 0.7–0.8 | 3 |
| 0.8–0.9 | 0 |
| 0.9–1.0 | 0 |
| unknown (not assessed) | 5 |

**False positives (risk higher than expected)** (0 shown)

None.

**False negatives (risk lower than expected)** (0 shown)

None.

## Extraction and evidence (test)

| Field | Exact match | n |
|---|---|---|
| estimate_amount | 100.0 % | 35 |
| estimate_date | 100.0 % | 35 |
| estimate_zone | 100.0 % | 35 |
| photo_damage | 100.0 % | 31 |
| photo_severity | 100.0 % | 31 |

Citations: 268, existing 100.0 %, supported at validator level 3 100.0 %. Schema errors (invalid LLM JSON, retried): 0. Explanation regenerations: 0. Explanations written by the LLM (not the template): 100.0 %.

## RAG (test)

Required clauses (labels) found among the clauses given to the arbiter: 96.2 %; cited by the decision: 96.2 %. Rule clauses in the hybrid retrieval top-3: 87.5 %.

| Scenario | n | Required clause recall | Rule clauses in top-3 |
|---|---|---|---|
| claimed_x1_2 | 2 | 75.0 % | 100.0 % |
| claimed_x2 | 2 | 100.0 % | 100.0 % |
| claimed_x4_and_early_estimate | 3 | 100.0 % | 100.0 % |
| clean_collision | 5 | 100.0 % | 100.0 % |
| clean_collision_fr | 4 | 87.5 % | 100.0 % |
| estimate_before_incident | 2 | 100.0 % | 100.0 % |
| estimate_same_day | 2 | 100.0 % | 100.0 % |
| glass | 1 | 100.0 % | 0.0 % |
| history_second_claim | 2 | 75.0 % | 100.0 % |
| mechanical_failure | 3 | 100.0 % | 100.0 % |
| missing_estimate | 4 | 100.0 % | 75.0 % |
| no_collision_coverage | 1 | 100.0 % | 100.0 % |
| no_damage_photo | 1 | 100.0 % | 100.0 % |
| no_photos | 2 | 100.0 % | 100.0 % |
| other_vehicle_incident | 1 | 100.0 % | 0.0 % |
| out_of_domain | 1 | 100.0 % | 0.0 % |
| theft | 1 | 100.0 % | 0.0 % |
| unreadable_estimate | 1 | 100.0 % | 100.0 % |
| zone_mismatch | 2 | 100.0 % | 100.0 % |

## Errors per stage (test)

3 cases have a wrong decision or route. Each is attributed to the first stage (in pipeline order) whose output differs from the expected intermediate value in the labels.

| Stage | Wrong cases attributed | Stage output agrees with labels |
|---|---|---|
| intake | 0 | 100.0 % |
| image | 0 | 100.0 % |
| document | 0 | 100.0 % |
| policy | 0 | 100.0 % |
| consistency | 3 | 92.5 % |
| fraud | 0 | 100.0 % |
| rag | 0 | 92.5 % |
| validator | 0 | 100.0 % |
| arbiter | 0 | – |

## Operations (test)

Latency per claim: mean 5.9 s, p50 4.0 s, p95 14.6 s. Cost per claim: mean $0.00034, p95 $0.00068, total $0.0135. LLM calls 111, cache hits 39.6 %, answered by the fallback provider 0.0 %.

| Agent | Calls | Cached | Failure rate | Fallback rate | p50 (ms) | p95 (ms) | Cost ($) |
|---|---|---|---|---|---|---|---|
| image_agent | 31 | 30 | 0.0 % | 0.0 % | 7 499.0 | 7 499.0 | 0.00051 |
| letter | 40 | 14 | 0.0 % | 0.0 % | 8 435.0 | 14 800.0 | 0.01299 |
| rag | 40 | 0 | 0.0 % | 0.0 % | 424.0 | 530.0 | 0.00000 |

## Perturbations

40 perturbed runs (one per test case). Explained the failure: 100.0 %; usable state (status set, partial EvidenceStore kept, `done` sent, letter): 100.0 %; routed correctly: 100.0 %.

| Perturbation | n | Explained | Usable state | Routed correctly |
|---|---|---|---|---|
| change_amount | 3 | 100.0 % | 100.0 % | 100.0 % |
| corrupt_file | 9 | 100.0 % | 100.0 % | 100.0 % |
| date_outside_policy | 6 | 100.0 % | 100.0 % | 100.0 % |
| delete_estimate | 7 | 100.0 % | 100.0 % | 100.0 % |
| delete_photos | 4 | – | 100.0 % | – |
| injection | 4 | – | 100.0 % | 100.0 % |
| irrelevant_image | 7 | 100.0 % | 100.0 % | 100.0 % |

## Dev vs test

| Metric | Dev | Test | Gap (points) | Flag (> 10) |
|---|---|---|---|---|
| Decision accuracy | 96.7 % | 92.5 % | 4.2 | no |
| Route accuracy | 96.7 % | 92.5 % | 4.2 | no |
| Human-review recall | 100.0 % | 100.0 % | 0.0 | no |
| Fraud-review F1 | 100.0 % | 100.0 % | 0.0 | no |
| Risk-level accuracy | 100.0 % | 100.0 % | 0.0 | no |
| Required clause recall | 98.3 % | 96.2 % | 2.1 | no |
| Invalid-citation rate | 0.0 % | 0.0 % | 0.0 | no |

## Per scenario

| Split | Scenario | n | Decision | Route |
|---|---|---|---|---|
| dev | after_policy_end | 2 | 100.0 % | 100.0 % |
| dev | before_policy_start | 3 | 100.0 % | 100.0 % |
| dev | claimed_lower | 4 | 75.0 % | 75.0 % |
| dev | claimed_x1_2 | 2 | 100.0 % | 100.0 % |
| dev | claimed_x2 | 3 | 100.0 % | 100.0 % |
| dev | claimed_x4_and_early_estimate | 1 | 100.0 % | 100.0 % |
| dev | clean_collision | 8 | 100.0 % | 100.0 % |
| dev | clean_collision_fr | 1 | 100.0 % | 100.0 % |
| dev | estimate_before_incident | 2 | 100.0 % | 100.0 % |
| dev | estimate_same_day | 2 | 100.0 % | 100.0 % |
| dev | glass | 2 | 100.0 % | 100.0 % |
| dev | history_second_claim | 2 | 100.0 % | 100.0 % |
| dev | injection_in_estimate | 4 | 75.0 % | 75.0 % |
| dev | mechanical_failure | 2 | 100.0 % | 100.0 % |
| dev | missing_estimate | 1 | 100.0 % | 100.0 % |
| dev | no_collision_coverage | 3 | 100.0 % | 100.0 % |
| dev | no_damage_photo | 3 | 100.0 % | 100.0 % |
| dev | no_photos | 1 | 100.0 % | 100.0 % |
| dev | other_vehicle_incident | 1 | 100.0 % | 100.0 % |
| dev | out_of_domain | 2 | 100.0 % | 100.0 % |
| dev | theft | 2 | 100.0 % | 100.0 % |
| dev | unreadable_estimate | 3 | 100.0 % | 100.0 % |
| dev | vehide_photo | 4 | 100.0 % | 100.0 % |
| dev | zone_mismatch | 2 | 100.0 % | 100.0 % |
| test | claimed_x1_2 | 2 | 50.0 % | 50.0 % |
| test | claimed_x2 | 2 | 100.0 % | 100.0 % |
| test | claimed_x4_and_early_estimate | 3 | 100.0 % | 100.0 % |
| test | clean_collision | 5 | 100.0 % | 100.0 % |
| test | clean_collision_fr | 4 | 75.0 % | 75.0 % |
| test | estimate_before_incident | 2 | 100.0 % | 100.0 % |
| test | estimate_same_day | 2 | 100.0 % | 100.0 % |
| test | glass | 1 | 100.0 % | 100.0 % |
| test | history_second_claim | 2 | 50.0 % | 50.0 % |
| test | mechanical_failure | 3 | 100.0 % | 100.0 % |
| test | missing_estimate | 4 | 100.0 % | 100.0 % |
| test | no_collision_coverage | 1 | 100.0 % | 100.0 % |
| test | no_damage_photo | 1 | 100.0 % | 100.0 % |
| test | no_photos | 2 | 100.0 % | 100.0 % |
| test | other_vehicle_incident | 1 | 100.0 % | 100.0 % |
| test | out_of_domain | 1 | 100.0 % | 100.0 % |
| test | theft | 1 | 100.0 % | 100.0 % |
| test | unreadable_estimate | 1 | 100.0 % | 100.0 % |
| test | zone_mismatch | 2 | 100.0 % | 100.0 % |

## LLM judge (comparative)

**Pending.** 20 test decisions (our explanation and the template one, with their evidence) are stored in results.json. The judge must be another provider than the writer, and its free-tier daily quota was used up on the day of the run: `make judge` runs it.

## Vision on VehiDE

VehiDE validation photos, 2026-12-10, model `gemini/gemini-3.5-flash-lite` (no fallback). Dev: 75 images per configuration; report half: winner only.

| Config (dev) | Damage recall | Severity exact | Severity ±1 | Negatives: no damage | Non-car rejected | Failed | Score | Cost |
|---|---|---|---|---|---|---|---|---|
| zero-minimal | 97 % | 55 % | 97 % | 38 % | 100 % | 3 | 0.723 | $0.0361 |
| zero-low | 98 % | 50 % | 98 % | 20 % | 100 % | 6 | 0.670 | $0.0344 |
| few-minimal | 98 % | 65 % | 98 % | 40 % | 100 % | 6 | 0.757 | $0.1226 |
| few-low | 98 % | 67 % | 96 % | 33 % | 100 % | 7 | 0.747 | $0.1223 |

**Winner on dev: `few-minimal`.** On the report half (8 damaged, 0 negatives, 0 non-car): damage recall 100 % (95 % CI 68 %–100 %), severity agreement with the proxy 50 % (±1 level: 88 %), negatives read as undamaged –, non-car images rejected – (is_vehicle false positives –), 67 failed calls.

| proxy \ got | none | minor | moderate | severe |
|---|---|---|---|---|
| minor | 0 | 2 | 0 | 0 |
| moderate | 0 | 0 | 1 | 0 |
| severe | 0 | 1 | 3 | 1 |

Method: severity labels are a proxy from damage types; negatives are damage-free crops of damaged photos (bounding boxes + margin), so they are not photos of undamaged cars; non-car images are synthetic drawings. VehiDE has no zone labels, so zones are not scored.

## Tabular fraud model (Kaggle)

Kaggle vehicle-claim fraud data (CC0), 15419 claims, fraud rate 6.0 %; stratified 60/20/20, seed 2026. Features: Days_Policy_Accident, Days_Policy_Claim, PastNumberOfClaims, BasePolicy, DayOfWeek, DayOfWeekClaimed, ClaimDelay, Deductible. Excluded: Fault, vehicle, driver, agent, police report, witness (not collected by the VeriClaim claim form).

| Model | Val PR-AUC | Test PR-AUC | Test ROC-AUC | Threshold (val max F1) | Test precision | Test recall | Test F1 | Flagged | Train time |
|---|---|---|---|---|---|---|---|---|---|
| logistic_regression | 0.1002 | 0.1008 | 0.6836 | 0.5246 | 9.2 % | 72.4 % | 0.1636 | 47.1 % | 0.1 s |
| lightgbm | 0.0902 | 0.0993 | 0.6856 | 0.0732 | 9.3 % | 73.0 % | 0.1652 | 47.0 % | 0.19 s |

Shipped: logistic regression (plain coefficients in `backend/app/models/fraud_tabular.json`). Best by validation PR-AUC: logistic_regression. A random ranking has PR-AUC = prevalence (6.0 %).

Logistic regression on test at the validation threshold: tp 134, fp 1319, fn 51, tn 1580. Operating point for 80 % validation recall: test precision 9.0 %, recall 76.8 %, 51.2 % of claims flagged. Strict "high" point (top 10 % of validation scores, used for `tabular_model_high`): test precision 9.8 %, recall 16.2 %, 9.9 % flagged (lift 1.6x over the base rate).

Cost of errors: a false positive sends an honest claim to an adjuster (minutes of work, a delayed payment); a false negative pays a fraudulent claim. Because the model only routes to review and never denies, a lower threshold is acceptable if review capacity allows; accuracy alone is meaningless here (flagging nothing is 94.0 % accurate).

**Population mismatch**: US claims from 1994–1996 with different products, deductibles (USD) and claim channels. The model is shown as information on the agent page and is not used for decisions unless it improves fraud F1 on our dev split (see the decision below).

**Noisy-OR decision** (eval dev split, 60 cases, mock mode): fraud-review F1 1.0 without the tabular signal vs 0.6667 with it (precision 1.0 vs 0.5, recall 1.0 vs 1.0; route accuracy 0.9333 vs 0.9167). The tabular model is therefore kept as information only (FRAUD_TABULAR_IN_SCORE=false).

## Orchestration latency

Dev split, live mode (answers replayed from the cache of the live bench run), 2 runs per setting in alternating order, one claim at a time. Before (`PIPELINE_CONCURRENCY=false`): mean 501.8 ms, p50 494 ms, p95 566 ms. After (`true`): mean 446.6 ms, p50 486 ms, p95 540 ms. Saving: 55.2 ms per claim on average. Decision accuracy unchanged: 0.9667 vs 0.9667. Step 3 makes no model call, so the gain is bounded by its database and policy work; the live latency (seconds) is the vision call and the explanation.

## Harder fraud cases (dev only, next to the thresholds)

10 dev-only cases next to the thresholds (amount ratio around 1.5, estimate one day early, weak signal + prior claim around the 0.60 fraud-review line), mock mode, not part of the frozen test split. Expected answers come from the written rules. In mock mode the documents are read by a deterministic parser, so this checks the rule arithmetic at the edges, not the model's reading.

Fraud-review precision 1.0, recall 1.0, F1 1.0 (tp 2, fp 0, fn 0); route accuracy 100 %; risk-level accuracy 100 %.

| Case | Scenario | Expected score | Score | Expected route / risk | Got route / risk | Correct |
|---|---|---|---|---|---|---|
| EV-9001 | ratio_1_45_no_signal | 0.120 | 0.120 | automatic / low | automatic / low | yes |
| EV-9002 | ratio_1_45_no_signal | 0.120 | 0.120 | automatic / low | automatic / low | yes |
| EV-9003 | ratio_1_55_alone | 0.428 | 0.428 | human_review / medium | human_review / medium | yes |
| EV-9004 | ratio_1_55_alone | 0.428 | 0.428 | human_review / medium | human_review / medium | yes |
| EV-9005 | estimate_1_day_early | 0.560 | 0.560 | human_review / medium | human_review / medium | yes |
| EV-9006 | estimate_1_day_early | 0.560 | 0.560 | human_review / medium | human_review / medium | yes |
| EV-9007 | ratio_1_6_and_prior_claim | 0.514 | 0.514 | human_review / medium | human_review / medium | yes |
| EV-9008 | ratio_1_6_and_prior_claim | 0.514 | 0.514 | human_review / medium | human_review / medium | yes |
| EV-9009 | estimate_1_day_early_and_prior_claim | 0.626 | 0.626 | fraud_review / high | fraud_review / high | yes |
| EV-9010 | estimate_1_day_early_and_prior_claim | 0.626 | 0.626 | fraud_review / high | fraud_review / high | yes |


## Limits

- Synthetic claims from hand-written templates: the labels encode the contract and our routing policy (one contradiction → human review, several → fraud review). They measure whether the system applies that policy on varied inputs, not whether the policy is right for real claims.
- Generated photos are drawings; only the dev split has real (VehiDE) photos. Vision on real photos is measured separately (Vision section).
- One run per case; live model answers vary between runs and are cached afterwards (reruns replay them).
- The fraud labels are routing labels on synthetic contradictions, not confirmed fraud.
- Small test split: per-scenario numbers rest on 1–5 cases each.
- Audio and real customer data are not covered.
