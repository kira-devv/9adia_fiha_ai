"""Block 6: step 3's work runs during step 2; decisions and the SSE order must not change."""

from __future__ import annotations

import json

import pytest

from app.main import create_app
from tests.conftest import make_settings, run_sample
from tests.test_uploads import EST, SVG

SAMPLES = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004", "CLM-DEMO-001"]


def comparable(c) -> dict:
    d = c.decision.model_dump(mode="json")
    store = c.evidence_store.model_dump(mode="json")
    return {"decision": {k: d[k] for k in ("decision", "route", "eligible_amount_eur", "confidence", "citations",
                                           "reasons", "explanation")},
            "evidences": sorted((e["evidence_id"], json.dumps(e["attributes"], sort_keys=True))
                                for e in store["evidences"]),
            "fraud": {k: store["fraud"][k] for k in ("score", "risk_level", "signals")}, "status": c.status}


async def run_all(tmp_path, concurrent: bool) -> dict:
    app = create_app(make_settings(tmp_path / str(concurrent), pipeline_concurrency=concurrent))
    async with app.router.lifespan_context(app):
        return {sid: comparable(await run_sample(app.state.svc, sid)) for sid in SAMPLES}


async def test_decisions_identical_with_and_without_concurrency(tmp_path):
    assert await run_all(tmp_path, True) == await run_all(tmp_path, False)


def parse_sse(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in lines and "data" in lines:
            out.append((lines["event"], json.loads(lines["data"])))
    return out


@pytest.mark.parametrize("concurrent", [True, False])
async def test_sse_order_is_kept(tmp_path, concurrent):
    import httpx

    app = create_app(make_settings(tmp_path, pipeline_concurrency=concurrent))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
            files = [("files", ("l.svg", SVG, "image/svg+xml")), ("files", ("est.txt", EST, "text/plain"))]
            from tests.test_uploads import FORM

            r = await client.post("/api/claims", data=FORM, files=files)
            ev = parse_sse((await client.get(f"/api/claims/{r.json()['claim_id']}/events")).text)
    steps = [(d["step"], d["state"]) for e, d in ev if e == "step"]
    names = ["reading_claim", "analyzing_photos", "checking_policy", "verifying_consistency", "preparing_result"]
    assert steps == [(n, st) for n in names for st in ("running", "done")]  # strictly 1 -> 5, each done last
    step2_done = next(i for i, (e, d) in enumerate(ev) if e == "step" and d["step"] == "analyzing_photos"
                      and d["state"] == "done")
    policy_ev = [i for i, (e, d) in enumerate(ev) if e == "evidence" and d["evidence"]["evidence_id"].startswith(
        "ev-policy-")]
    assert policy_ev and min(policy_ev) > step2_done  # policy evidence only after step 2 is done
    assert ev[-1][0] == "done"
