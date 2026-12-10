"""FraudAggregator: explainable noisy-OR over risk indicators. Indicators are never proof of fraud.

score = 1 - (1 - BASE) * prod(1 - w_i)
Order of gates:
  1. coverage gate: an exclusion applies -> no payout -> risk "low" (anomalies stay in consistency.issues)
  2. critical evidence missing (no usable estimate amount) -> risk "unknown", score = BASE (never raised)
  3. otherwise thresholds: < medium -> low, <= high -> medium, > high -> high
"""

from __future__ import annotations

from ..domain import EvidenceStore, Fraud, FraudSignal
from .consistency import Finding

BASE = 0.12
WEIGHTS = {
    "estimate_before_incident": 0.50,
    "amount_mismatch": 0.35,
    "severity_amount_mismatch": 0.20,
    "declared_before_incident": 0.60,
    "prior_claims_same_policy": 0.15,
    "tabular_model_high": 0.20,  # only with FRAUD_TABULAR_IN_SCORE=true (off by default, see docs/DECISIONS.md)
}


def noisy_or(weights: list[float]) -> float:
    p = 1 - BASE
    for w in weights:
        p *= 1 - w
    return round(1 - p, 4)


def aggregate(store: EvidenceStore, findings: list[Finding], *, coverage_gate: bool, critical_missing: bool,
              medium: float, high: float, tabular: dict | None = None, tabular_in_score: bool = False) -> Fraud:
    if coverage_gate:
        return Fraud(score=BASE, risk_level="low", signals=[], tabular=tabular,
                     note="Coverage gate: an exclusion applies, so there is no payout and no risk scoring. "
                          "Anomalies stay listed in the consistency check.")
    if critical_missing:
        return Fraud(score=BASE, risk_level="unknown", signals=[], tabular=tabular,
                     note="A critical piece of evidence (repair estimate) is missing or unreadable, so risk is not "
                          "assessed. Missing evidence is not a risk indicator (C-03).")
    sigs = [FraudSignal(signal_id=x.code, weight=WEIGHTS[x.code], description=x.message, evidence_ids=x.evidence_ids)
            for x in findings if x.fraud_signal and x.code in WEIGHTS]
    hist = store.get("ev-history-prior-claims")
    if hist and hist.attributes.get("count", 0) >= 1:
        sigs.append(FraudSignal(signal_id="prior_claims_same_policy", weight=WEIGHTS["prior_claims_same_policy"],
                                description=f"{hist.attributes['count']} other claim(s) on the same policy in the last "
                                            f"12 months.", evidence_ids=["ev-history-prior-claims"]))
    if tabular_in_score and tabular and tabular["high"] and store.get("ev-risk-tabular"):
        sigs.append(FraudSignal(signal_id="tabular_model_high", weight=WEIGHTS["tabular_model_high"],
                                description=f"The tabular model's score ({tabular['score']:.2f}) is in its top 10 % "
                                            f"band (trained on other data: an indicator, not a finding).",
                                evidence_ids=["ev-risk-tabular"]))
    score = noisy_or([s.weight for s in sigs])
    level = "low" if score < medium else "medium" if score <= high else "high"
    return Fraud(score=score, risk_level=level, signals=[s.signal_id for s in sigs], signal_details=sigs,
                 tabular=tabular)
