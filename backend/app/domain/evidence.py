"""EvidenceStore models. Pure Pydantic, no I/O.

Compatible with contracts/evidence-store.schema.json (required fields and enums kept).
Extensions are documented in docs/API_CONTRACT.md:
  - Evidence: agent, file_id, mock, status
  - source_type adds "history" (prior claims read from our own DB) and "model" (ev-risk-tabular, only when the
    tabular fraud model is part of the score)
  - fraud: risk_level, signal_details, note, tabular
  - store: status, errors, rejections
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SourceType = Literal["form", "image", "pdf", "audio", "contract", "history", "model"]
ClaimStatus = Literal[
    "ok",
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]
ErrorCode = Literal[
    "invalid_input",
    "out_of_domain",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
    "llm_unavailable",
]
RiskLevel = Literal["low", "medium", "high", "unknown"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]
Stage = Literal[
    "intake", "form", "policy", "image", "doc", "history", "rag",
    "consistency", "fraud", "arbiter", "validator", "letter", "orchestrator",
]


class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str = ""
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)
    # --- extensions ---
    agent: str = ""
    file_id: str | None = None  # uploaded file this evidence was read from (for previews)
    mock: bool = False  # True when produced by LLM_MODE=mock stub, never in a live demo
    status: Literal["ok", "low_quality", "extraction_failed"] = "ok"


class FraudSignal(BaseModel):
    signal_id: str  # e.g. estimate_before_incident
    weight: float
    description: str  # neutral wording: "risk indicator", never "fraud"
    evidence_ids: list[str] = Field(default_factory=list)


class Fraud(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)  # signal_ids, schema-compatible
    risk_level: RiskLevel = "unknown"
    signal_details: list[FraudSignal] = Field(default_factory=list)
    note: str = ""  # e.g. "coverage gate: exclusion applies, no payout"
    tabular: dict[str, Any] | None = None  # tabular model output (information; reasoning/tabular.py)


class Consistency(BaseModel):
    status: ConsistencyStatus = "consistent"
    issues: list[str] = Field(default_factory=list)


class PipelineError(BaseModel):
    code: ErrorCode
    stage: Stage
    message: str
    file_id: str | None = None
    evidence_id: str | None = None


class Rejection(BaseModel):
    """An LLM or arbiter output that failed validation. Kept visible, never fixed silently."""

    stage: Stage
    attempt: int
    output: Any
    errors: list[str]
    ts: str


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: Fraud = Field(default_factory=lambda: Fraud(score=0.0))
    consistency: Consistency = Field(default_factory=Consistency)
    # --- extensions ---
    status: ClaimStatus = "ok"
    errors: list[PipelineError] = Field(default_factory=list)
    rejections: list[Rejection] = Field(default_factory=list)

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}
