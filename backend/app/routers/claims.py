"""Claim read endpoints: list, detail, files (by ID only), letter PDF, full report PDF."""

from __future__ import annotations

import io
import re
from pathlib import Path

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, Response

from ..domain import ClaimDetail, ClaimSummary
from ..orchestrator import Services
from .uploads import err

router = APIRouter()
SAFE = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def summarize(c: ClaimDetail) -> ClaimSummary:
    d = c.decision
    img = next((f.url for f in c.files if f.kind == "image" and f.status == "ok"), None)
    fr = c.evidence_store.fraud
    done = c.pipeline_state == "done"
    return ClaimSummary(
        claim_id=c.claim_id, created_at=c.created_at, source=c.source, sample_id=c.sample_id,
        policy_id=c.form.policy_id, incident_type=c.form.incident_type, incident_date=c.form.incident_date,
        pipeline_state=c.pipeline_state, status=c.status, decision=d.decision if d else None,
        route=d.route if d else None, risk_level=fr.risk_level if done else None,
        fraud_score=fr.score if done else None, eligible_amount_eur=d.eligible_amount_eur if d else None,
        thumbnail_url=img, review_action=c.review.action if c.review else None)


def _split(v: str | None) -> list[str] | None:
    return [x.strip() for x in v.split(",") if x.strip()] if v else None


@router.get("/api/claims", response_model=list[ClaimSummary])
async def list_claims(request: Request, route: str | None = Query(None), status: str | None = Query(None),
                      source: str | None = Query(None)):
    svc: Services = request.app.state.svc
    return [summarize(c) for c in await svc.db.list_claims(_split(route), _split(status), source)]


@router.get("/api/claims/{claim_id}", response_model=ClaimDetail)
async def get_claim(claim_id: str, request: Request):
    svc: Services = request.app.state.svc
    c = await svc.db.get_claim(claim_id) if SAFE.match(claim_id) else None
    return c if c else err(404, "not_found", "Claim not found.")


@router.get("/api/claims/{claim_id}/files/{file_id}")
async def get_file(claim_id: str, file_id: str, request: Request):
    svc: Services = request.app.state.svc
    if not (SAFE.match(claim_id) and SAFE.match(file_id)):
        return err(404, "not_found", "File not found.")
    inp = await svc.db.get_input(claim_id)
    f = next((f for f in (inp.files if inp else []) if f.file_id == file_id), None)
    if not f or not f.path or f.status == "invalid_input":
        return err(404, "not_found", "File not found.")
    p = Path(f.path).resolve()
    if svc.storage.root not in p.parents or not p.exists():
        return err(404, "not_found", "File not found.")
    return FileResponse(p, media_type=f.content_type,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600",
                                 "Content-Disposition": "inline"})


@router.get("/api/claims/{claim_id}/letter.pdf")
async def letter_pdf(claim_id: str, request: Request):
    svc: Services = request.app.state.svc
    c = await svc.db.get_claim(claim_id) if SAFE.match(claim_id) else None
    if not c:
        return err(404, "not_found", "Claim not found.")
    if not c.letter:
        return err(409, "not_ready", "The letter is not ready yet.")
    return Response(render_pdf(c.letter.text), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{claim_id}-letter.pdf"',
                             "X-Content-Type-Options": "nosniff"})


@router.get("/api/claims/{claim_id}/report.pdf")
async def report_pdf(claim_id: str, request: Request):
    """Full client report: decision, the amount explained, "How we decided", the evidence list and cited clauses."""
    from ..report import render_report_pdf

    svc: Services = request.app.state.svc
    c = await svc.db.get_claim(claim_id) if SAFE.match(claim_id) else None
    if not c:
        return err(404, "not_found", "Claim not found.")
    if c.pipeline_state != "done" or c.decision is None:
        return err(409, "not_ready", "The report is ready once the analysis is finished.")
    return Response(render_report_pdf(c), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{claim_id}-report.pdf"',
                             "X-Content-Type-Options": "nosniff"})


def render_pdf(text: str) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="VeriClaim Mutual - claim letter",
                            leftMargin=56, rightMargin=56, topMargin=56, bottomMargin=56)
    styles = getSampleStyleSheet()
    story = []
    for i, block in enumerate(text.split("\n\n")):
        style = styles["Heading3"] if i == 0 else styles["BodyText"]
        story += [Paragraph(escape(block).replace("\n", "<br/>"), style), Spacer(1, 8)]
    doc.build(story)
    return buf.getvalue()
