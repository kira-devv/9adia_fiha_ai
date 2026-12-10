"""Demo helpers: run the synthetic cases from the UI, reset demo data."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Request

from ..domain import CreateClaimResponse, SampleInfo
from ..infra.security import UploadRejected, escape_name, validate_file
from ..normalize import load_samples
from ..orchestrator import Services, create_claim, new_claim_id, run_pipeline, to_file_info
from .uploads import err, store_validated

router = APIRouter()


@router.get("/api/samples", response_model=list[SampleInfo])
async def samples():
    return [s.info for s in load_samples().values()]


async def start_sample(svc: Services, sample_id: str) -> CreateClaimResponse | None:
    case = load_samples().get(sample_id)
    if case is None:
        return None
    claim_id = new_claim_id()
    stored = []
    for p in case.attachments:
        v = validate_file(p.name, p.read_bytes())  # same validation path as user uploads
        stored.append(await store_validated(svc, claim_id, escape_name(p.name), v))
    await create_claim(svc, claim_id, case.form, stored, source="sample", sample_id=sample_id,
                       inline_policy=case.inline_policy, notes=case.notes)
    return CreateClaimResponse(claim_id=claim_id, files=[to_file_info(claim_id, f) for f in stored])


@router.post("/api/samples/{sample_id}/run", status_code=202, response_model=CreateClaimResponse)
async def run_sample(sample_id: str, request: Request, background: BackgroundTasks):
    svc: Services = request.app.state.svc
    try:
        res = await start_sample(svc, sample_id)
    except UploadRejected as e:
        return err(e.status, e.code, e.message)
    if res is None:
        return err(404, "not_found", "Unknown sample.")
    background.add_task(run_pipeline, svc, res.claim_id)
    return res


@router.post("/api/demo/reset")
async def reset(request: Request):
    svc: Services = request.app.state.svc
    n = await svc.db.reset()
    svc.storage.reset()
    return {"deleted": n}
