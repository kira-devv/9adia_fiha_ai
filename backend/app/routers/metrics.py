"""GET /api/metrics, /api/health, /api/eval/results."""

from __future__ import annotations

import json
from collections import defaultdict

from fastapi import APIRouter, Request

from ..config import REPO_ROOT
from ..orchestrator import Services
from .uploads import err

router = APIRouter()
VERSION = "0.1.0"


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    k = max(0, min(len(v) - 1, int(round(p / 100 * (len(v) - 1)))))
    return float(v[k])


@router.get("/api/metrics")
async def metrics(request: Request):
    svc: Services = request.app.state.svc
    calls = await svc.db.llm_calls_all()
    by: dict[str, list] = defaultdict(list)
    for c in calls:
        by[c.agent].append(c)
    agents = {}
    for a, cs in by.items():
        lat = [c.latency_ms for c in cs if not c.cached]
        fails = sum(not c.ok for c in cs)
        agents[a] = {"calls": len(cs), "failures": fails, "failure_rate": round(fails / len(cs), 3),
                     "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95),
                     "cost_usd": round(sum(c.cost_usd for c in cs), 6)}
    done = [c for c in await svc.db.list_claims(limit=10_000) if c.pipeline_state == "done"]
    lat = [c.metrics.latency_ms for c in done]
    rec = [c.metrics.rag_recall_at_k for c in done if c.metrics.rag_recall_at_k is not None]
    return {
        "agents": agents,
        "claims": {"count": len(done), "latency_p50_ms": pct(lat, 50), "latency_p95_ms": pct(lat, 95),
                   "cost_mean_usd": round(sum(c.metrics.cost_usd for c in done) / len(done), 6) if done else 0.0},
        "regenerations": sum(c.metrics.regenerations for c in done),
        "citation_invalid": sum(c.status == "citation_invalid" for c in done),
        "rag": {"recall_at_k_mean": round(sum(rec) / len(rec), 4) if rec else None, "claims": len(rec),
                "k": max((c.metrics.rag_k for c in done), default=0)},
    }


@router.get("/api/health")
async def health(request: Request):
    svc: Services = request.app.state.svc
    return {"status": "ok", "llm_mode": svc.settings.llm_mode, "version": VERSION}


@router.get("/api/eval/results")
async def eval_results():
    p = REPO_ROOT / "eval" / "results.json"
    if not p.exists():
        return err(404, "not_found", "Evaluation has not been run yet (make eval).")
    return json.loads(p.read_text())
