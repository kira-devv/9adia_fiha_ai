"""FormAgent: structured form fields -> ev-form-* evidence. Deterministic."""

from __future__ import annotations

from ..domain import AgentOutput, ClaimForm, Evidence
from ..domain.vocab import fold

SEVERE = ("major", "severe", "heavy", "total", "totaled", "destroyed", "important", "grave", "majeur", "detruit")
MINOR = ("minor", "scratch", "low speed", "small", "light", "slight", "leger", "rayure", "petit", "faible vitesse")


def declared_severity(description: str) -> str:
    d = fold(description)
    if any(k in d for k in SEVERE):
        return "severe"
    if any(k in d for k in MINOR):
        return "minor"
    return "moderate"


def run(form: ClaimForm) -> AgentOutput:
    sev = declared_severity(form.description)
    evs = [
        Evidence(evidence_id="ev-form-incident-date", source_type="form", source_ref="form#/incident_date",
                 claim=f"The declared incident date is {form.incident_date}.", confidence=1.0,
                 attributes={"incident_date": form.incident_date}, agent="form_agent"),
        Evidence(evidence_id="ev-form-incident-type", source_type="form", source_ref="form#/incident_type",
                 claim=f"The declared incident type is {form.incident_type}.", confidence=1.0,
                 attributes={"incident_type": form.incident_type}, agent="form_agent"),
        Evidence(evidence_id="ev-form-description", source_type="form", source_ref="form#/description",
                 claim=f"Claimant description: \"{form.description[:300]}\" (declared severity: {sev}).",
                 confidence=0.9, attributes={"description": form.description[:2000], "declared_severity": sev},
                 agent="form_agent"),
    ]
    if form.claimed_amount_eur is not None:
        evs.append(Evidence(evidence_id="ev-form-claimed-amount", source_type="form",
                            source_ref="form#/claimed_amount_eur",
                            claim=f"The claimed amount is {form.claimed_amount_eur:g} EUR.", confidence=1.0,
                            attributes={"amount_eur": form.claimed_amount_eur}, agent="form_agent"))
    if form.declared_at:
        evs.append(Evidence(evidence_id="ev-form-declared-at", source_type="form", source_ref="form#/declared_at",
                            claim=f"The claim was declared on {form.declared_at[:10]}.", confidence=1.0,
                            attributes={"declared_at": form.declared_at[:10]}, agent="form_agent"))
    return AgentOutput(evidences=evs)
