"""History: prior claims on the same policy (read by the orchestrator from our DB) -> citable evidence."""

from __future__ import annotations

from ..domain import AgentOutput, Evidence


def run(policy_id: str, prior_claim_ids: list[str]) -> AgentOutput:
    if not prior_claim_ids:
        return AgentOutput()
    n = len(prior_claim_ids)
    return AgentOutput(evidences=[Evidence(
        evidence_id="ev-history-prior-claims", source_type="history", source_ref=f"claims-db#policy/{policy_id}",
        claim=f"{n} other claim(s) were filed on policy {policy_id} in the last 12 months.", confidence=1.0,
        attributes={"policy_id": policy_id, "claim_ids": prior_claim_ids[:20], "count": n, "window_months": 12},
        agent="history_agent")])
