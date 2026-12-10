"""Tabular fraud model (logistic regression trained by eval/fraud_tabular.py on Kaggle CC0 data). Pure code, no I/O
beyond reading the shipped coefficients once.

Features come only from the EvidenceStore (policy start, incident date, prior claims, coverages, deductible) and the
claim date, binned exactly as in the training data. The model was trained on another population (US claims,
1994-1996): its output is information shown to the agent, and enters the noisy-OR only when
FRAUD_TABULAR_IN_SCORE=true (see docs/DECISIONS.md for the measured effect).
"""

from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..domain import Evidence, EvidenceStore

MODEL_FILE = Path(__file__).resolve().parents[1] / "models" / "fraud_tabular.json"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@lru_cache
def load_model() -> dict | None:
    return json.loads(MODEL_FILE.read_text()) if MODEL_FILE.exists() else None


def _days_bin(n: int) -> str:
    return "none" if n <= 0 else "1 to 7" if n <= 7 else "8 to 15" if n <= 15 else "15 to 30" if n <= 30 \
        else "more than 30"


def _claims_bin(n: int) -> str:
    return "none" if n <= 0 else "1" if n == 1 else "2 to 4" if n <= 4 else "more than 4"


def _delay_bin(days: int) -> str:
    weeks = days // 7
    return "same week" if weeks <= 0 else "1 to 2 weeks" if weeks <= 2 else "3 to 4 weeks" if weeks <= 4 \
        else "more than 4 weeks"


def _base_policy(coverage: list[str]) -> str:
    if not any("collision" in c for c in coverage):
        return "Liability"
    return "Collision" if len(coverage) == 1 else "All Perils"


def features(store: EvidenceStore, claim_date: str) -> dict[str, Any] | None:
    """Raw features from the store, or None when the policy or the incident date is missing."""
    validity, inc = store.get("ev-policy-validity"), store.get("ev-form-incident-date")
    cov, ded = store.get("ev-policy-coverage"), store.get("ev-policy-deductible")
    start = validity.attributes.get("effective_from") if validity else None
    incident = inc.attributes.get("incident_date") if inc else None
    if not (start and incident and cov):
        return None
    try:
        d_start, d_inc, d_claim = (date.fromisoformat(x[:10]) for x in (start, incident, claim_date))
    except ValueError:
        return None
    hist = store.get("ev-history-prior-claims")
    prior = int(hist.attributes.get("count", 0)) if hist else 0
    return {
        "Days_Policy_Accident": _days_bin((d_inc - d_start).days),
        "Days_Policy_Claim": _days_bin((d_claim - d_start).days),
        "PastNumberOfClaims": _claims_bin(prior),
        "BasePolicy": _base_policy(list(cov.attributes.get("coverage", []))),
        "DayOfWeek": DAYS[d_inc.weekday()],
        "DayOfWeekClaimed": DAYS[d_claim.weekday()],
        "ClaimDelay": _delay_bin((d_claim - d_inc).days),
        "Deductible": float(ded.attributes.get("deductible_eur", 0)) if ded else 0.0,
    }


def score(x: dict[str, Any], model: dict) -> float:
    z = model["intercept"]
    for k, levels in model["categorical"].items():
        if x[k] != levels[0]:
            z += model["coefficients"].get(f"{k}={x[k]}", 0.0)
    for k, (lo, hi) in model["numeric"].items():
        z += model["coefficients"][k] * (min(max(x[k], lo), hi) - lo) / (hi - lo)
    return 1 / (1 + math.exp(-z))


def assess(store: EvidenceStore, claim_date: str) -> dict[str, Any] | None:
    """{score, high, threshold_high, features, model, note} or None (no model file or missing inputs)."""
    model = load_model()
    x = features(store, claim_date) if model else None
    if x is None:
        return None
    p = round(score(x, model), 4)
    return {"score": p, "high": p >= model["threshold_high"], "threshold_high": model["threshold_high"],
            "features": x, "model": f"{model['model']} {model['version']}",
            "note": "Trained on another population (Kaggle CC0, US claims 1994-1996); weak signal "
                    f"(test PR-AUC {model['test_metrics']['test_pr_auc']} vs base rate "
                    f"{model['test_prevalence']}). Information only unless enabled in the score."}


def evidence(info: dict[str, Any], used: bool) -> Evidence:
    return Evidence(
        evidence_id="ev-risk-tabular", source_type="model", source_ref="backend/app/models/fraud_tabular.json",
        claim=(f"A tabular model trained on other claims data gives a review score of {info['score']:.2f}"
               f"{' (top 10 % band)' if info['high'] else ''}."), confidence=1.0, agent="tabular_model",
        attributes={k: info[k] for k in ("score", "high", "threshold_high", "features", "model")} | {"used": used})
