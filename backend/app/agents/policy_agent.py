"""PolicyAgent: policy record -> ev-policy-* evidence. Deterministic (dates compared in code)."""

from __future__ import annotations

from ..domain import AgentOutput, ClaimForm, Evidence, PipelineError, Policy


def run(form: ClaimForm, policy: Policy | None) -> AgentOutput:
    if policy is None:
        return AgentOutput(errors=[PipelineError(code="invalid_input", stage="policy",
                                                 message=f"Policy {form.policy_id} was not found.")])
    ref = policy.source_ref or f"policies.json#{policy.policy_id}"
    evs = [
        Evidence(evidence_id="ev-policy-coverage", source_type="contract", source_ref=f"{ref}/coverage",
                 claim=f"Policy {policy.policy_id} covers: {', '.join(policy.coverage) or 'nothing listed'}.",
                 confidence=1.0, attributes={"policy_id": policy.policy_id, "coverage": policy.coverage},
                 agent="policy_agent"),
        Evidence(evidence_id="ev-policy-deductible", source_type="contract", source_ref=f"{ref}/deductible_eur",
                 claim=f"The policy deductible is {policy.deductible_eur:g} EUR.", confidence=1.0,
                 attributes={"deductible_eur": policy.deductible_eur}, agent="policy_agent"),
    ]
    d = form.incident_date
    if policy.effective_from and policy.effective_to:
        valid = policy.effective_from <= d <= policy.effective_to  # ISO dates compare lexicographically
        evs.append(Evidence(
            evidence_id="ev-policy-validity", source_type="contract", source_ref=f"{ref}/effective",
            claim=f"The policy is valid from {policy.effective_from} to {policy.effective_to}; the incident date "
                  f"{d} is {'inside' if valid else 'outside'} this period.",
            confidence=1.0, agent="policy_agent",
            attributes={"effective_from": policy.effective_from, "effective_to": policy.effective_to,
                        "valid_on_incident_date": valid}))
    else:
        evs.append(Evidence(
            evidence_id="ev-policy-validity", source_type="contract", source_ref=f"{ref}",
            claim="The claim file states the coverage is active but gives no policy dates; validity is assumed.",
            confidence=0.75, agent="policy_agent",
            attributes={"effective_from": None, "effective_to": None, "valid_on_incident_date": True,
                        "assumed": True}))
    return AgentOutput(evidences=evs)
