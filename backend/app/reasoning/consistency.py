"""ConsistencyAuditor: deterministic cross-checks over the EvidenceStore.

Produces the Consistency block plus structured Findings that the FraudAggregator turns into risk indicators.
"""

from __future__ import annotations

from pydantic import BaseModel

from ..domain import Consistency, EvidenceStore
from ..domain.vocab import SEVERITY_MAX_AMOUNT, SEVERITY_ORDER, zones_match

AMOUNT_RATIO = 1.5


class Finding(BaseModel):
    code: str  # estimate_before_incident, amount_mismatch, severity_amount_mismatch, declared_before_incident, ...
    hard: bool  # hard = inconsistent, soft = ambiguous
    message: str
    evidence_ids: list[str]
    fraud_signal: bool = False


def _attr(store: EvidenceStore, eid: str, key: str):
    e = store.get(eid)
    return e.attributes.get(key) if e else None


def audit(store: EvidenceStore) -> tuple[Consistency, list[Finding]]:
    f: list[Finding] = []
    incident = _attr(store, "ev-form-incident-date", "incident_date")
    est_date = _attr(store, "ev-pdf-estimate-date", "estimate_date")
    declared = _attr(store, "ev-form-declared-at", "declared_at")
    claimed = _attr(store, "ev-form-claimed-amount", "amount_eur")
    estimate = _attr(store, "ev-pdf-estimate-amount", "amount_eur")
    est_zone = _attr(store, "ev-pdf-estimate-zone", "zone")
    valid = _attr(store, "ev-policy-validity", "valid_on_incident_date")
    declared_sev = _attr(store, "ev-form-description", "declared_severity")
    images = [e for e in store.evidences if e.source_type == "image"]
    vehicle_imgs = [e for e in images if e.attributes.get("is_vehicle", True)]
    damaged = [e for e in vehicle_imgs if e.attributes.get("damage")]

    if incident and est_date and est_date < incident:
        f.append(Finding(code="estimate_before_incident", hard=True, fraud_signal=True,
                         message=f"The repair estimate ({est_date}) is dated before the declared incident ({incident}).",
                         evidence_ids=["ev-pdf-estimate-date", "ev-form-incident-date"]))
    if incident and declared and declared < incident:
        f.append(Finding(code="declared_before_incident", hard=True, fraud_signal=True,
                         message=f"The claim was declared ({declared}) before the incident date ({incident}).",
                         evidence_ids=["ev-form-declared-at", "ev-form-incident-date"]))
    if claimed and estimate:
        ratio = max(claimed, estimate) / max(min(claimed, estimate), 1)
        if ratio > AMOUNT_RATIO:
            f.append(Finding(code="amount_mismatch", hard=True, fraud_signal=claimed > estimate,
                             message=f"The claimed amount ({claimed:g} EUR) differs from the estimate "
                                     f"({estimate:g} EUR), ratio {ratio:.1f}.",
                             evidence_ids=["ev-form-claimed-amount", "ev-pdf-estimate-amount"]))
    if valid is False:
        f.append(Finding(code="outside_policy_period", hard=True,
                         message=f"The incident date ({incident}) is outside the policy period.",
                         evidence_ids=["ev-form-incident-date", "ev-policy-validity"]))
    if images and not vehicle_imgs:
        f.append(Finding(code="irrelevant_images", hard=False, message="None of the photos shows a vehicle.",
                         evidence_ids=[e.evidence_id for e in images]))
    elif images and len(vehicle_imgs) < len(images):
        f.append(Finding(code="irrelevant_images", hard=False, message="Some photos do not show a vehicle.",
                         evidence_ids=[e.evidence_id for e in images if not e.attributes.get("is_vehicle", True)]))
    if vehicle_imgs and not damaged:
        f.append(Finding(code="no_visible_damage", hard=False,
                         message="No photo shows visible damage, while damage is declared.",
                         evidence_ids=[e.evidence_id for e in vehicle_imgs]))
    if vehicle_imgs and claimed:
        observed = max((e.attributes.get("severity", "none") for e in vehicle_imgs), key=lambda s: SEVERITY_ORDER.get(s, 0))
        if claimed > SEVERITY_MAX_AMOUNT.get(observed, float("inf")):
            f.append(Finding(code="severity_amount_mismatch", hard=False, fraud_signal=True,
                             message=f"The claimed amount ({claimed:g} EUR) is high for "
                                     + ("photos that show no visible damage" if observed == "none"
                                        else f"the {observed} damage seen in the photos")
                                     + (f" (declared severity: {declared_sev})." if declared_sev else "."),
                             evidence_ids=["ev-form-claimed-amount"] + [e.evidence_id for e in vehicle_imgs]
                             + (["ev-form-description"] if declared_sev else [])))
    if est_zone and damaged:
        matches = [zones_match(est_zone, e.attributes.get("zone")) for e in damaged]
        if all(m is False for m in matches):
            f.append(Finding(code="zone_mismatch", hard=False,
                             message=f"The estimate zone ({est_zone}) does not match the damaged zone seen in the photos.",
                             evidence_ids=["ev-pdf-estimate-zone"] + [e.evidence_id for e in damaged]))
    itype = _attr(store, "ev-form-incident-type", "incident_type")
    if itype == "mechanical_failure" and est_zone and zones_match(est_zone, "engine") is False:
        f.append(Finding(code="estimate_type_mismatch", hard=False,
                         message=f"The estimate covers body work ({est_zone}), not a mechanical failure.",
                         evidence_ids=["ev-pdf-estimate-zone", "ev-form-incident-type"]))
    if store.get("ev-pdf-estimate-amount") is None:
        f.append(Finding(code="missing_estimate", hard=False,
                         message="No usable repair estimate: the claimed amount cannot be verified.",
                         evidence_ids=["ev-form-claimed-amount"] if claimed else []))

    status = "inconsistent" if any(x.hard for x in f) else "ambiguous" if f else "consistent"
    return Consistency(status=status, issues=[x.message for x in f]), f
