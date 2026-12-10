"""Internal pipeline models (not part of the public API). Pure Pydantic, no I/O."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .claim import ClaimForm
from .evidence import Evidence, PipelineError, Rejection


class Policy(BaseModel):
    policy_id: str
    product: str = ""
    effective_from: str | None = None
    effective_to: str | None = None
    coverage: list[str] = Field(default_factory=list)  # normalised: collision_damage, theft, glass, ...
    deductible_eur: float = 0
    source_ref: str = ""


class StoredFile(BaseModel):
    """A validated upload as the pipeline sees it. `path` is only read by specialist agents."""

    file_id: str
    kind: Literal["image", "document"]
    path: str  # PNG for images, original for documents
    original_name: str
    content_type: str
    ext: str  # original extension (.svg, .png, .pdf, .txt, ...)
    size_bytes: int
    sha256: str
    status: Literal["ok", "low_quality", "invalid_input"] = "ok"
    message: str | None = None
    mock_hint: str | None = None  # SVG <title>/<desc> text, used ONLY by the mock vision stub


class ClaimInput(BaseModel):
    claim_id: str
    form: ClaimForm
    files: list[StoredFile] = Field(default_factory=list)
    inline_policy: Policy | None = None  # from a claim file that embeds its policy (sample-claim)
    source: Literal["upload", "sample"] = "upload"


class AgentOutput(BaseModel):
    """What every specialist returns to the orchestrator. Agents never raise past this."""

    evidences: list[Evidence] = Field(default_factory=list)
    errors: list[PipelineError] = Field(default_factory=list)
    rejections: list[Rejection] = Field(default_factory=list)
