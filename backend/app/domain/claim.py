"""Claim-level API models (REST). Pure Pydantic, no I/O."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .decision import Clause, Decision, DecisionValue, Letter, Route
from .evidence import ClaimStatus, EvidenceStore, RiskLevel

IncidentType = Literal["collision", "mechanical_failure", "theft", "glass", "other"]
PipelineState = Literal["queued", "running", "done"]
StepName = Literal[
    "reading_claim", "analyzing_photos", "checking_policy", "verifying_consistency", "preparing_result",
]
StepState = Literal["pending", "running", "done", "failed"]
ReviewAction = Literal["approve", "override", "request_info"]


class ClaimForm(BaseModel):
    policy_id: str
    incident_date: str  # ISO date YYYY-MM-DD
    incident_type: IncidentType
    description: str
    claimed_amount_eur: float | None = None
    declared_at: str | None = None  # ISO datetime
    location: str | None = None
    language: Literal["fr", "en"] = "en"


class FileInfo(BaseModel):
    file_id: str
    original_name: str  # escaped, display only
    kind: Literal["image", "document"]
    content_type: str  # of the served file (image/png for converted SVG)
    size_bytes: int
    status: Literal["ok", "low_quality", "invalid_input"] = "ok"
    message: str | None = None
    url: str  # /api/claims/{claim_id}/files/{file_id}


class StepStatus(BaseModel):
    step: StepName
    state: StepState = "pending"
    message: str = ""
    ts: str | None = None


class TimelineEntry(BaseModel):
    key: Literal["submitted", "analysis_completed", "decision_ready", "reviewed"]
    label: str
    ts: str


class Review(BaseModel):
    action: ReviewAction
    comment: str = ""
    reviewer: str
    override_decision: DecisionValue | None = None
    override_route: Route | None = None
    ts: str


class ClaimMetrics(BaseModel):
    latency_ms: int = 0
    cost_usd: float = 0.0
    llm_calls: int = 0
    regenerations: int = 0
    rag_recall_at_k: float | None = None  # share of the rule's clauses found in the retrieval top-k (None if RAG failed)
    rag_k: int = 0


class ClaimDetail(BaseModel):
    claim_id: str
    created_at: str
    updated_at: str
    source: Literal["upload", "sample"] = "upload"
    sample_id: str | None = None  # kit sample label; stored and displayed only, never read by the pipeline
    pipeline_state: PipelineState = "queued"
    status: ClaimStatus = "ok"
    form: ClaimForm
    files: list[FileInfo] = Field(default_factory=list)
    evidence_store: EvidenceStore  # includes fraud, consistency, errors, rejections
    clauses: list[Clause] = Field(default_factory=list)
    decision: Decision | None = None
    letter: Letter | None = None
    steps: list[StepStatus] = Field(default_factory=list)
    timeline: list[TimelineEntry] = Field(default_factory=list)
    review: Review | None = None
    metrics: ClaimMetrics = Field(default_factory=ClaimMetrics)
    normalization_notes: list[str] = Field(default_factory=list)


class ClaimSummary(BaseModel):
    claim_id: str
    created_at: str
    source: Literal["upload", "sample"]
    sample_id: str | None = None
    policy_id: str
    incident_type: IncidentType
    incident_date: str
    pipeline_state: PipelineState
    status: ClaimStatus
    decision: DecisionValue | None = None
    route: Route | None = None
    risk_level: RiskLevel | None = None
    fraud_score: float | None = None
    eligible_amount_eur: float | None = None
    thumbnail_url: str | None = None
    review_action: ReviewAction | None = None


class CreateClaimResponse(BaseModel):
    claim_id: str
    files: list[FileInfo]


class ReviewRequest(BaseModel):
    action: ReviewAction
    comment: str = Field(default="", max_length=2000)
    reviewer: str = Field(min_length=1, max_length=100)
    override_decision: DecisionValue | None = None
    override_route: Route | None = None


class SampleInfo(BaseModel):
    sample_id: str
    title: str
    description: str


class ApiErrorDetail(BaseModel):
    file: str | None = None
    message: str


class ApiError(BaseModel):
    code: str  # invalid_input | file_too_large | rate_limited | not_found
    message: str
    details: list[ApiErrorDetail] = Field(default_factory=list)
