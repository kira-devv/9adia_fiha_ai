"""Clause, arbiter decision, letter. Pure Pydantic, no I/O."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

DecisionValue = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]


class Clause(BaseModel):
    clause_id: str = Field(pattern=r"^C-\d{2}$")
    title: str
    text: str  # verbatim from the contract
    score: float = 0.0  # hybrid retrieval score (BM25 + embeddings)
    selected_by: Literal["rule", "rag", "rule+rag"] = "rule"


class ReasonValue(BaseModel):
    """A value a reason relies on. Level-3 validation checks it equals the cited evidence."""

    field: str
    value: Any
    evidence_id: str | None = None  # which cited evidence holds this field


class Reason(BaseModel):
    code: str  # e.g. coverage_active, exclusion_mechanical, deductible_applied
    text: str
    citations: list[str] = Field(default_factory=list)  # ev-… and C-.. ids
    values: list[ReasonValue] = Field(default_factory=list)


class Decision(BaseModel):
    decision: DecisionValue
    route: Route
    reasons: list[Reason] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)  # union of reason citations
    confidence: float = Field(ge=0, le=1)
    eligible_amount_eur: float | None = None
    needs_human_review: bool = False
    explanation: str = ""
    explanation_source: Literal["llm", "template"] = "template"
    regenerations: int = 0


class Letter(BaseModel):
    language: Literal["fr", "en"]
    text: str
    paragraph_source: Literal["llm", "template"] = "template"
