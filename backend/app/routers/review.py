"""POST /api/claims/{id}/review: agent action. The pipeline output is never modified; the review sits next to it."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..domain import ClaimDetail, Review, ReviewRequest, TimelineEntry
from ..infra.llm_gateway import now_iso
from ..orchestrator import Services
from .claims import SAFE
from .uploads import err

router = APIRouter()


@router.post("/api/claims/{claim_id}/review", response_model=ClaimDetail)
async def review(claim_id: str, body: ReviewRequest, request: Request):
    svc: Services = request.app.state.svc
    c = await svc.db.get_claim(claim_id) if SAFE.match(claim_id) else None
    if not c:
        return err(404, "not_found", "Claim not found.")
    if c.pipeline_state != "done":
        return err(409, "not_ready", "The claim is still being processed.")
    if body.action == "override" and body.override_decision is None:
        return err(422, "validation_error", "override requires override_decision.")
    ts = now_iso()
    c.review = Review(action=body.action, comment=body.comment, reviewer=body.reviewer,
                      override_decision=body.override_decision if body.action == "override" else None,
                      override_route=body.override_route if body.action == "override" else None, ts=ts)
    label = {"approve": "Reviewed: approved", "override": "Reviewed: decision overridden",
             "request_info": "Reviewed: more information requested"}[body.action]
    c.timeline.append(TimelineEntry(key="reviewed", label=label, ts=ts))
    c.updated_at = ts
    await svc.db.save_claim(c)
    return c
