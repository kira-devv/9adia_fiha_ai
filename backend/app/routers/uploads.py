"""POST /api/claims: multipart form + files, validated before anything is stored."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Form, Request, UploadFile
from fastapi.responses import JSONResponse

from ..domain import ApiError, ApiErrorDetail, ClaimForm, CreateClaimResponse, StoredFile
from ..infra.security import UploadRejected, ValidatedFile, escape_name, validate_file
from ..orchestrator import Services, create_claim, new_claim_id, run_pipeline, to_file_info

router = APIRouter()
CHUNK = 64 * 1024
_hits: dict[str, deque] = defaultdict(deque)


def rate_limited(ip: str, per_min: int) -> bool:
    now = time.monotonic()
    q = _hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= per_min:
        return True
    q.append(now)
    return False


def err(status: int, code: str, message: str, details: list[ApiErrorDetail] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=ApiError(code=code, message=message,
                                                             details=details or []).model_dump())


async def store_validated(svc: Services, claim_id: str, original_name: str, v: ValidatedFile) -> StoredFile:
    file_id = uuid.uuid4().hex[:12]
    path = svc.storage.save(claim_id, file_id, v.out_ext, v.data) if v.data else None
    return StoredFile(file_id=file_id, kind=v.kind, path=str(path) if path else "", original_name=original_name,
                      content_type=v.content_type, ext=v.ext, size_bytes=len(v.data), sha256=v.sha256,
                      status=v.status, message=v.message, mock_hint=v.mock_hint)


@router.post("/api/claims", status_code=202, response_model=CreateClaimResponse)
async def create(request: Request, background: BackgroundTasks,
                 policy_id: str = Form(..., max_length=64), incident_date: str = Form(...),
                 incident_type: str = Form(...), description: str = Form(..., min_length=3, max_length=2000),
                 claimed_amount_eur: float | None = Form(None), language: str = Form("en"),
                 files: list[UploadFile] | None = None):
    svc: Services = request.app.state.svc
    s = svc.settings
    ip = request.client.host if request.client else "unknown"
    if rate_limited(ip, s.upload_rate_per_min):
        return err(429, "rate_limited", f"Too many uploads: max {s.upload_rate_per_min} per minute.")
    try:
        d = date.fromisoformat(incident_date)
        if d > date.today():
            raise ValueError("future")
        form = ClaimForm(policy_id=policy_id.strip(), incident_date=d.isoformat(), incident_type=incident_type,
                         description=description.strip(), claimed_amount_eur=claimed_amount_eur,
                         language=language if language in ("fr", "en") else "en", declared_at=None)
        if claimed_amount_eur is not None and not (0 <= claimed_amount_eur <= 1_000_000):
            raise ValueError("amount")
    except ValueError as e:
        return err(422, "validation_error", f"Invalid form field ({str(e)[:120]}).")

    files = [f for f in (files or []) if f.filename]
    if len(files) > s.max_files:
        return err(413, "file_too_large", f"Too many files: max {s.max_files}.")
    max_file, max_total = s.max_file_mb * 1024 * 1024, s.max_total_mb * 1024 * 1024
    total = 0
    raw: list[tuple[str, bytes]] = []
    for f in files:
        buf = bytearray()
        while chunk := await f.read(CHUNK):  # never trust Content-Length
            buf += chunk
            total += len(chunk)
            if len(buf) > max_file:
                return err(413, "file_too_large", f"File exceeds {s.max_file_mb} MB.",
                           [ApiErrorDetail(file=escape_name(f.filename), message="too large")])
            if total > max_total:
                return err(413, "file_too_large", f"Upload exceeds {s.max_total_mb} MB in total.")
        raw.append((f.filename, bytes(buf)))

    validated: list[tuple[str, ValidatedFile]] = []
    problems: list[UploadRejected] = []
    for name, data in raw:
        try:
            validated.append((escape_name(name), validate_file(name, data)))
        except UploadRejected as e:
            problems.append(e)
    if problems:
        status = 415 if any(p.status == 415 for p in problems) else problems[0].status
        return err(status, "invalid_input", "Some files were rejected. Nothing was stored.",
                   [ApiErrorDetail(file=p.file, message=p.message) for p in problems])

    claim_id = new_claim_id()
    stored = [await store_validated(svc, claim_id, n, v) for n, v in validated]
    await create_claim(svc, claim_id, form, stored, source="upload")
    background.add_task(run_pipeline, svc, claim_id)
    return CreateClaimResponse(claim_id=claim_id, files=[to_file_info(claim_id, f) for f in stored])
