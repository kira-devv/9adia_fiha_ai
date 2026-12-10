"""Blind arbiter: deterministic rules over the validated EvidenceStore + retrieved clauses ONLY.

Structural blindness (checked by tests/test_arbiter_blind.py with `ast`): this module must not import
agents, infra, os, pathlib, or call open(). It never sees file paths or raw documents.
"""

from __future__ import annotations

from typing import Any

from ..domain import Clause, Decision, EvidenceStore, Reason, ReasonValue
from ..domain.vocab import DEGRADED_ERROR_CODES

# evidence id -> attribute that carries its main value (used to state the values a reason relies on)
PRIMARY_ATTR = {
    "ev-form-incident-date": "incident_date", "ev-form-incident-type": "incident_type",
    "ev-form-claimed-amount": "amount_eur", "ev-form-declared-at": "declared_at",
    "ev-policy-coverage": "coverage", "ev-policy-deductible": "deductible_eur",
    "ev-policy-validity": "valid_on_incident_date", "ev-pdf-estimate-amount": "amount_eur",
    "ev-pdf-estimate-date": "estimate_date", "ev-pdf-estimate-zone": "zone",
    "ev-history-prior-claims": "count",
}
INCIDENT_TO_COVERAGE = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}


class _Ctx:
    def __init__(self, store: EvidenceStore, clauses: list[Clause]):
        self.store = store
        self.have = {c.clause_id for c in clauses}

    def attr(self, eid: str, key: str) -> Any:
        e = self.store.get(eid)
        return e.attributes.get(key) if e else None

    def conf(self, eid: str) -> float | None:
        e = self.store.get(eid)
        return e.confidence if e else None

    def reason(self, code: str, text: str, ev_ids: list[str], clause_ids: list[str]) -> Reason:
        evs = [e for e in dict.fromkeys(ev_ids) if self.store.get(e)]
        # only clauses the arbiter actually received may be cited; a missing one leaves the reason
        # without a clause and the validator (level 2) rejects the decision -> human review
        cls = [c for c in clause_ids if c in self.have]
        values = []
        for e in evs:
            key = PRIMARY_ATTR.get(e)
            if e.startswith("ev-image-"):
                key = "damage"
            if key is not None and key in self.store.get(e).attributes:
                values.append(ReasonValue(field=key, value=self.store.get(e).attributes[key], evidence_id=e))
        return Reason(code=code, text=text, citations=evs + cls, values=values)


def _decision(decision: str, route: str, reasons: list[Reason], confidence: float,
              eligible: float | None = None) -> Decision:
    cites = list(dict.fromkeys(c for r in reasons for c in r.citations))
    return Decision(decision=decision, route=route, reasons=reasons, citations=cites,
                    confidence=round(max(0.0, min(1.0, confidence)), 2), eligible_amount_eur=eligible,
                    needs_human_review=route != "automatic", explanation=template_explanation(reasons),
                    explanation_source="template")


def template_explanation(reasons: list[Reason]) -> str:
    return " ".join(f"{r.text} [{', '.join(r.citations)}]" if r.citations else r.text for r in reasons)


def decide(store: EvidenceStore, clauses: list[Clause], *, min_confidence_auto: float = 0.7) -> Decision:
    x = _Ctx(store, clauses)
    errors = {e.code for e in store.errors}
    images = [e for e in store.evidences if e.source_type == "image" and e.attributes.get("is_vehicle", True)]
    damaged = [e.evidence_id for e in images if e.attributes.get("damage")]
    itype = x.attr("ev-form-incident-type", "incident_type")
    coverage = x.attr("ev-policy-coverage", "coverage")
    valid = x.attr("ev-policy-validity", "valid_on_incident_date")

    # 1. out of domain / no policy -> a human must look
    if "out_of_domain" in errors:
        return _decision("undetermined", "human_review", [x.reason(
            "out_of_domain", "The claim does not appear to concern a vehicle; it cannot be assessed automatically.",
            ["ev-form-description", "ev-form-incident-type"], ["C-03"])], 0.5)
    if coverage is None:
        return _decision("undetermined", "human_review", [x.reason(
            "policy_missing", "The policy could not be found, so coverage cannot be checked.",
            ["ev-form-incident-type"], ["C-03"])], 0.4)

    # 2. coverage gate: exclusions and missing coverage are decided before any risk consideration
    if itype == "mechanical_failure":
        reasons = [x.reason("exclusion_mechanical", "Mechanical failure without a collision is excluded.",
                            ["ev-form-incident-type", "ev-form-description"], ["C-02"])]
        if "collision_damage" not in coverage:
            reasons.append(x.reason("coverage_missing", "The policy does not include collision damage coverage.",
                                    ["ev-policy-coverage"], ["C-02"]))
        c = min(x.conf("ev-form-incident-type") or 0, x.conf("ev-policy-coverage") or 0) * 0.95
        return _decision("not_covered", "automatic" if c >= min_confidence_auto else "human_review", reasons, c, 0)
    needed = INCIDENT_TO_COVERAGE.get(itype or "")
    if itype != "collision":
        return _decision("undetermined", "human_review", [x.reason(
            "no_clause_for_type", f"The contract has no clause for the incident type '{itype}'.",
            ["ev-form-incident-type", "ev-policy-coverage"], ["C-03"])], 0.5)
    if needed not in coverage:
        return _decision("not_covered", "automatic", [x.reason(
            "coverage_missing", "The policy does not include collision damage coverage.",
            ["ev-form-incident-type", "ev-policy-coverage"], ["C-01"])], 0.95, 0)
    if valid is False:
        # a denial on dates may come from a typo in the form: deny, but let a human confirm
        return _decision("not_covered", "human_review", [x.reason(
            "outside_policy_period", "The incident date is outside the policy period.",
            ["ev-form-incident-date", "ev-policy-validity"], ["C-01"])], 0.9, 0)

    coverage_reason = x.reason(
        "coverage_active", "Collision damage is covered and the incident date is inside the policy period.",
        ["ev-form-incident-type", "ev-form-incident-date", "ev-policy-coverage", "ev-policy-validity"], ["C-01"])

    # 3. missing critical evidence -> human review, never a risk signal
    if store.get("ev-pdf-estimate-amount") is None:
        reasons = [x.reason("missing_evidence", "No usable repair estimate was provided, so the amount cannot be "
                                                "verified.", ["ev-form-claimed-amount", "ev-form-description"],
                            ["C-03"])]
        if images and not damaged:
            reasons.append(x.reason("damage_not_visible", "The submitted photos show no visible damage.",
                                    [e.evidence_id for e in images], ["C-03"]))
        return _decision("undetermined", "human_review", reasons, 0.5)

    # 4. risk indicators -> review (never an automatic refusal, never an accusation)
    risk = store.fraud.risk_level
    signal_ids = [i for s in store.fraud.signal_details for i in s.evidence_ids]
    if risk in ("high", "medium"):
        reasons = [coverage_reason, x.reason(
            "material_contradictions", "Dates, amounts or damage contradict each other; these risk indicators "
                                       "require a review.", signal_ids, ["C-04"])]
        return _decision("undetermined", "fraud_review" if risk == "high" else "human_review", reasons, 0.6)
    if store.consistency.status == "inconsistent":
        return _decision("undetermined", "human_review", [coverage_reason, x.reason(
            "material_contradictions", "Some details of the file contradict each other and must be checked.",
            signal_ids or ["ev-form-claimed-amount", "ev-pdf-estimate-amount", "ev-policy-validity"], ["C-04"])], 0.6)
    if store.consistency.status == "ambiguous":
        return _decision("undetermined", "human_review", [coverage_reason, x.reason(
            "consistency_review", "The photos or documents do not clearly confirm the declared damage.",
            damaged or [e.evidence_id for e in images] or ["ev-form-description"], ["C-01"])], 0.6)

    # 5. covered: amount computed in code
    estimate = float(x.attr("ev-pdf-estimate-amount", "amount_eur"))
    deductible = float(x.attr("ev-policy-deductible", "deductible_eur") or 0)
    eligible = max(0.0, estimate - deductible)
    reasons = [coverage_reason]
    if damaged:
        reasons.append(x.reason("damage_consistent", "The photos show damage consistent with the declared event.",
                                damaged + ["ev-form-description"], ["C-01"]))
    reasons.append(x.reason(
        "deductible_applied", f"Eligible amount = estimate {estimate:g} EUR - deductible {deductible:g} EUR = "
                              f"{eligible:g} EUR.", ["ev-pdf-estimate-amount", "ev-policy-deductible"], ["C-05"]))
    critical = [x.conf("ev-pdf-estimate-amount"), x.conf("ev-policy-validity"), x.conf("ev-form-incident-type")]
    if damaged:
        critical.append(max(x.conf(e) or 0 for e in damaged))
    confidence = min(c for c in critical if c is not None) * 1.0  # rule certainty 1.0 on the clean path
    degraded = errors & DEGRADED_ERROR_CODES
    route = "automatic" if confidence >= min_confidence_auto and not degraded else "human_review"
    if degraded:
        reasons.append(x.reason("extraction_issue", "Some documents could not be fully read; a reviewer will "
                                                    "confirm the decision.", [], ["C-03"]))
    return _decision("covered", route, reasons, confidence, eligible)
