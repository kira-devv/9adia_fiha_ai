"""SSE event payloads. Pure Pydantic, no I/O.

Wire format (one event):
    id: <seq>
    event: <type>
    data: <json payload>
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .claim import StepName, StepState
from .decision import DecisionValue, Route
from .evidence import ClaimStatus, Evidence, PipelineError, RiskLevel

EventType = Literal["step", "evidence", "decision", "error", "done"]


class StepEvent(BaseModel):
    step: StepName
    state: StepState
    message: str
    ts: str


class EvidenceEvent(BaseModel):
    evidence: Evidence
    ts: str


class DecisionEvent(BaseModel):
    decision: DecisionValue
    route: Route
    risk_level: RiskLevel
    fraud_score: float
    eligible_amount_eur: float | None
    confidence: float
    ts: str


class ErrorEvent(BaseModel):
    error: PipelineError
    ts: str


class DoneEvent(BaseModel):
    claim_id: str
    status: ClaimStatus
    decision: DecisionValue | None
    route: Route | None
    ts: str


class StoredEvent(BaseModel):
    seq: int  # sent as SSE `id:`; strictly increasing per claim
    type: EventType
    data: StepEvent | EvidenceEvent | DecisionEvent | ErrorEvent | DoneEvent
