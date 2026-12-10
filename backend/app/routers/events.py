"""GET /api/claims/{id}/events: SSE. Replays stored history (after Last-Event-ID), then live, ends on `done`."""

from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from ..orchestrator import Services
from .claims import SAFE
from .uploads import err

router = APIRouter()


@router.get("/api/claims/{claim_id}/events")
async def events(claim_id: str, request: Request):
    svc: Services = request.app.state.svc
    if not SAFE.match(claim_id) or not await svc.db.get_claim(claim_id):
        return err(404, "not_found", "Claim not found.")
    try:
        last = int(request.headers.get("last-event-id") or request.query_params.get("last_event_id") or 0)
    except ValueError:
        last = 0
    hb = float(getattr(request.app.state, "sse_heartbeat_s", 15.0))

    async def stream():
        yield "retry: 3000\n\n"
        async for ev in svc.bus.subscribe(claim_id, last, heartbeat_s=hb):
            if await request.is_disconnected():
                return
            if ev is None:
                yield ": heartbeat\n\n"
                continue
            data = ev.data.model_dump(mode="json") if hasattr(ev.data, "model_dump") else ev.data
            yield f"id: {ev.seq}\nevent: {ev.type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                                      "Connection": "keep-alive"})
