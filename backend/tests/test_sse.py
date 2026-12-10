"""SSE: history replay for late clients, Last-Event-ID resume, live delivery, ends with `done`."""

from __future__ import annotations

import asyncio
import json

from app.orchestrator import run_pipeline
from app.routers.samples import start_sample


def parse(text: str) -> list[dict]:
    out = []
    for block in text.split("\n\n"):
        ev = {}
        for line in block.splitlines():
            if line.startswith("id: "):
                ev["id"] = int(line[4:])
            elif line.startswith("event: "):
                ev["event"] = line[7:]
            elif line.startswith("data: "):
                ev["data"] = json.loads(line[6:])
        if "event" in ev:
            out.append(ev)
    return out


async def test_late_client_gets_full_replay_ending_with_done(client):
    r = await client.post("/api/samples/CLM-SYN-001/run")
    cid = r.json()["claim_id"]  # the pipeline already finished (background task)
    res = await client.get(f"/api/claims/{cid}/events")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert res.headers["x-accel-buffering"] == "no"
    evs = parse(res.text)
    assert evs[-1]["event"] == "done" and evs[-1]["data"]["decision"] == "covered"
    assert [e["id"] for e in evs] == sorted(e["id"] for e in evs)
    steps = [(e["data"]["step"], e["data"]["state"]) for e in evs if e["event"] == "step"]
    names = ["reading_claim", "analyzing_photos", "checking_policy", "verifying_consistency", "preparing_result"]
    assert [s for s, st in steps if st == "done"] == names
    assert any(e["event"] == "evidence" for e in evs) and any(e["event"] == "decision" for e in evs)


async def test_last_event_id_resumes(client):
    cid = (await client.post("/api/samples/CLM-SYN-002/run")).json()["claim_id"]
    all_evs = parse((await client.get(f"/api/claims/{cid}/events")).text)
    resumed = parse((await client.get(f"/api/claims/{cid}/events", headers={"Last-Event-ID": "5"})).text)
    assert [e["id"] for e in resumed] == [e["id"] for e in all_evs if e["id"] > 5]
    assert any(e["event"] == "error" for e in all_evs)  # missing estimate is reported live


async def test_live_subscriber_receives_events_in_order(svc):
    res = await start_sample(svc, "CLM-SYN-003")
    got = []

    async def listen():
        async for ev in svc.bus.subscribe(res.claim_id, 0, heartbeat_s=0.05):
            if ev is not None:
                got.append(ev)

    task = asyncio.create_task(listen())
    await asyncio.sleep(0.1)  # subscriber is waiting before anything is published
    await run_pipeline(svc, res.claim_id)
    await asyncio.wait_for(task, 5)
    assert got[-1].type == "done" and got[-1].data.route == "fraud_review"
    assert [e.seq for e in got] == list(range(1, len(got) + 1))


async def test_unknown_claim_404(client):
    assert (await client.get("/api/claims/VC-NOPE/events")).status_code == 404
