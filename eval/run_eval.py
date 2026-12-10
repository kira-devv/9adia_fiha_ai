"""Evaluation runner: generated cases through the REAL API (ASGI client, temp DB), then metrics + report.

    python eval/run_eval.py [--mode live|mock] [--split dev|test|all] [--limit N] [--no-perturb] [--no-judge]
                            [--concurrency 4] [--out eval/results.json]

Live mode by default (keys from .env). The LLM disk cache (LLM_CACHE_DIR) is shared with the app, so reruns are free.
The test split is frozen: the run refuses to start if eval/test_split.sha256 does not match the generated files.
Writes results.json (machine-readable) and report.md next to it; keeps the vision / fraud_tabular sections written
by eval/vision_eval.py and eval/fraud_tabular.py.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

import metrics as M
import perturb as P
from gen_cases import HASH_FILE, LABELS, split_hash

CASES = ROOT / "eval" / "cases"
MIME = {".svg": "image/svg+xml", ".txt": "text/plain", ".pdf": "application/pdf", ".jpg": "image/jpeg",
        ".png": "image/png"}
KEEP_SECTIONS = ("vision", "fraud_tabular", "orchestration", "fraud_hard")


def setup_env(mode: str, tmp: Path) -> None:
    """A temp data dir = kit contract + kit policies + generated policies; temp DB and uploads. Must run before
    the backend is imported (settings are read once)."""
    data = tmp / "data"
    syn = data / "synthetic-dataset"
    syn.mkdir(parents=True)
    shutil.copytree(ROOT / "database/synthetic-dataset/contracts", syn / "contracts")
    pols = json.loads((ROOT / "database/synthetic-dataset/policies.json").read_text())
    pols += json.loads((CASES / "policies.json").read_text())
    (syn / "policies.json").write_text(json.dumps(pols))
    shutil.copy(ROOT / "database/synthetic-dataset/claims.json", syn / "claims.json")
    for d in ("sample-claim", "vehide"):
        if (ROOT / "database" / d).exists():
            (data / d).symlink_to(ROOT / "database" / d)
    os.environ.update(LLM_MODE=mode, DATA_DIR=str(data), DATABASE_URL=f"sqlite+aiosqlite:///{tmp / 'eval.db'}",
                      UPLOAD_DIR=str(tmp / "uploads"), UPLOAD_RATE_PER_MIN="1000000")
    sys.path.insert(0, str(ROOT / "backend"))


def check_hash(cases: Path | None = None, hash_file: Path = HASH_FILE, labels: Path | None = None) -> str:
    cases, labels = cases or CASES, labels or LABELS
    if not hash_file.exists():
        sys.exit("eval/test_split.sha256 is missing: generate the cases with `python eval/gen_cases.py --write-hash`.")
    want = hash_file.read_text().split()[0]
    got = split_hash(cases, labels)
    if got != want:
        sys.exit(f"REFUSED: the frozen test split changed (sha256 {got[:12]}… != {want[:12]}…). Regenerate it with "
                 f"the committed seed/n (`python eval/gen_cases.py`) and do not edit test cases.")
    return want


def files_of(folder: Path, names: list[str]) -> list[tuple[str, bytes]]:
    return [(n, (folder / n).read_bytes()) for n in names]


async def post(client, form: dict, files: list[tuple[str, bytes]]):
    data = {k: str(v) for k, v in form.items() if v is not None}
    up = [("files", (n, b, MIME.get(Path(n).suffix, "application/octet-stream"))) for n, b in files]
    r = await client.post("/api/claims", data=data, files=up)
    if r.status_code != 202:
        return None, r
    cid = r.json()["claim_id"]
    detail = (await client.get(f"/api/claims/{cid}")).json()
    ev = (await client.get(f"/api/claims/{cid}/events")).text
    done = "event: done" in ev.strip().split("\n\n")[-1]
    return detail, done


def summarize(detail: dict, contract_ids: set[str]) -> tuple[dict, dict]:
    from app.domain import Decision, EvidenceStore
    from app.reasoning.validator import validate_decision

    d, s = detail["decision"], detail["evidence_store"]
    ids = {e["evidence_id"] for e in s["evidences"]}
    cites = d["citations"]
    exist = [c for c in cites if (c in ids if c.startswith("ev-") else c in contract_ids)]
    l3 = [e for e in validate_decision(Decision.model_validate(d), EvidenceStore.model_validate(s), contract_ids)
          if e.startswith("L3")]
    supported = [c for c in exist if not any(c in e for e in l3)]
    got = {
        "decision": d["decision"], "route": d["route"], "eligible_amount_eur": d["eligible_amount_eur"],
        "confidence": d["confidence"], "risk": s["fraud"]["risk_level"], "score": s["fraud"]["score"],
        "signals": s["fraud"]["signals"], "status": detail["status"], "consistency": s["consistency"]["status"],
        "issues": s["consistency"]["issues"], "clauses": [c["clause_id"] for c in detail["clauses"]],
        "citations": cites, "errors": [{k: e[k] for k in ("code", "stage", "message")} for e in s["errors"]],
        "evidences": [{"evidence_id": e["evidence_id"], "source_type": e["source_type"],
                       "attributes": e["attributes"]} for e in s["evidences"]],
        "schema_rejections": sum(r["stage"] in ("image", "doc") for r in s["rejections"]),
        "regenerations": d["regenerations"], "explanation_source": d["explanation_source"],
        "explanation": d["explanation"], "rag_recall_at_k": detail["metrics"].get("rag_recall_at_k"),
    }
    checks = {"citations_valid": len(exist) == len(cites) and detail["status"] != "citation_invalid",
              "n_citations": len(cites), "n_citations_exist": len(exist), "n_citations_supported": len(supported)}
    return got, checks


def git_commit() -> str:
    try:
        sha = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "backend"], cwd=ROOT, check=False).returncode != 0
        return sha + ("+dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


async def main(a) -> int:
    global CASES, LABELS
    CASES, LABELS = Path(a.cases), Path(a.labels)
    if not LABELS.exists():
        sys.exit("No generated cases: run `python eval/gen_cases.py` first (deterministic, seed in eval/test_split.sha256).")
    labels = [json.loads(line) for line in LABELS.read_text().splitlines()]
    if a.split in ("test", "all"):
        test_hash = check_hash()
    else:
        test_hash = HASH_FILE.read_text().split()[0] if HASH_FILE.exists() else None
    chosen = [x for x in labels if a.split == "all" or x["split"] == a.split]
    if a.limit:
        chosen = chosen[: a.limit]
    tmp = Path(tempfile.mkdtemp(prefix="vericlaim-eval-"))
    setup_env(a.mode, tmp)

    import httpx

    from app.config import get_settings
    from app.main import create_app

    s = get_settings()
    primary = {"vision": s.vision_model, "doc": s.doc_model, "text": s.text_model, "embed": s.embed_model}
    app = create_app(s)
    records, prows = [], []
    t_start = time.perf_counter()
    async with app.router.lifespan_context(app):
        svc = app.state.svc
        contract_ids = svc.contract.ids
        sem = asyncio.Semaphore(a.concurrency)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://eval",
                                     timeout=600) as client:

            async def one(lab: dict, idx: int):
                folder = CASES / lab["case_id"]
                claim = json.loads((folder / "claim.json").read_text())
                async with sem:
                    if claim.get("prior"):
                        await post(client, claim["prior"]["form"], files_of(folder, claim["prior"]["attachments"]))
                    detail, done = await post(client, claim["form"], files_of(folder, claim["attachments"]))
                    if detail is None:
                        print(f"  {lab['case_id']}: upload refused {done.status_code} {done.text[:200]}")
                        return
                    got, checks = summarize(detail, contract_ids)
                    e = lab["expected"]
                    rec = {"case_id": lab["case_id"], "split": lab["split"], "claim_id": detail["claim_id"],
                           "label": lab, "got": got, "checks": checks, "events_done": done,
                           "language": claim["form"]["language"],
                           "correct": {"decision": got["decision"] == e["decision"], "route": got["route"] == e["route"]},
                           "ops": {"latency_ms": detail["metrics"]["latency_ms"],
                                   "cost_usd": detail["metrics"]["cost_usd"]}}
                    records.append(rec)
                    kind = None if a.no_perturb or lab["split"] != perturb_split else P.pick(claim, idx)
                    if kind:
                        spec = P.apply(kind, folder, claim, e["should_route_human"], e["decision"])
                        pd, pdone = await post(client, spec["form"], spec["files"])
                        if pd is None:
                            prows.append({"case_id": lab["case_id"], "kind": kind, "usable": False, "explained": False,
                                          "routed_ok": False, "should_route_human": spec["should_route_human"],
                                          "status": f"HTTP {pdone.status_code}", "route": None})
                        else:
                            base_amt = (lab["intermediate"]["estimate"] or {}).get("amount")
                            prows.append({"case_id": lab["case_id"], "claim_id": pd["claim_id"],
                                          **P.judge(kind, spec, pd, pdone, base_amt)})
                    print(f"  {lab['case_id']} {lab['scenario']:30} {got['decision']}/{got['route']} "
                          f"{'OK' if all(rec['correct'].values()) else 'WRONG'}"
                          f"{'  + ' + kind if kind else ''}", flush=True)

            perturb_split = "test" if a.split in ("test", "all") else a.split
            await asyncio.gather(*(one(lab, i) for i, lab in enumerate(chosen)))

        # LLM calls per claim (the gateway records every call, cached or not)
        calls = defaultdict(list)
        for c in await svc.db.llm_calls_all():
            prim = primary.get(c.role, "")
            fb = c.ok and not c.model.startswith("mock") and c.model.split("/")[-1] != prim.split("/")[-1]
            calls[c.claim_id].append({"agent": c.agent, "role": c.role, "model": c.model, "latency_ms": c.latency_ms,
                                      "cost_usd": c.cost_usd, "ok": c.ok, "cached": c.cached, "fallback": fb,
                                      "tokens_in": c.tokens_in, "tokens_out": c.tokens_out})
        for r in records:
            r["ops"]["llm_calls"] = calls.get(r["claim_id"], [])
        all_cost = sum(c["cost_usd"] for cs in calls.values() for c in cs)

        judge_res, judge_items = None, None
        if a.mode == "live":
            judge_items = await build_judge_items(svc, records, a.judge_n)
            if not a.no_judge:
                judge_res = await run_judge(s, judge_items)
                judge_res = judge_res if judge_res and judge_res["n"] else None

    wall = time.perf_counter() - t_start
    records.sort(key=lambda r: r["case_id"])
    thresholds = {"fraud_medium": s.fraud_medium_threshold, "fraud_high": s.fraud_high_threshold,
                  "min_confidence_auto": s.min_confidence_auto}
    splits = {sp: M.compute([r for r in records if r["split"] == sp], thresholds) for sp in ("dev", "test")}
    splits = {k: v for k, v in splits.items() if v["n"]}
    headline_split = "test" if "test" in splits else next(iter(splits))
    results = {
        "meta": {"date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "git_commit": git_commit(),
                 "mode": a.mode, "split": a.split, "headline_split": headline_split, "n_cases": len(records),
                 "limit": a.limit, "seed_and_n": HASH_FILE.read_text().split(None, 1)[1].strip()
                 if HASH_FILE.exists() else None, "test_split_sha256": test_hash,
                 "models": {"vision": s.vision_model, "vision_fallback": s.vision_fallback, "doc": s.doc_model,
                            "doc_fallback": s.doc_fallback, "text": s.text_model, "text_fallback": s.text_fallback,
                            "embed": s.embed_model, "judge": judge_model(s) if judge_res else None,
                            "vision_reasoning": s.vision_reasoning, "text_reasoning": s.text_reasoning,
                            "image_fewshot": s.image_fewshot} if a.mode == "live" else {"all": "mock stub"},
                 "concurrency": {"cases": a.concurrency, "llm": s.llm_concurrency}, "wall_time_s": round(wall, 1),
                 "total_llm_cost_usd": round(all_cost + (judge_res or {}).get("cost_usd", 0), 6)},
        "headline": headline(splits[headline_split]),
        "splits": splits,
        "dev_vs_test": M.dev_vs_test(splits.get("dev"), splits.get("test")) if len(splits) == 2 else None,
        "perturbations": M.perturbation_summary(prows),
        "judge": judge_res,
        "judge_items": judge_items,
        "cases": [compact(r) for r in records],
    }
    out = Path(a.out)
    if out.exists():
        old = json.loads(out.read_text())
        for k in KEEP_SECTIONS:
            if old.get(k) is not None:
                results[k] = old[k]
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    import report

    out.with_name("report.md").write_text(report.render(results))
    h = results["headline"]
    print(f"\n{len(records)} cases in {wall:.0f} s, mode={a.mode}. {headline_split}: decision {h['decision_accuracy']}, "
          f"route {h['route_accuracy']}, invalid citations {h['invalid_citation_rate']}, fraud F1 {h['fraud_f1']}, "
          f"cost ${results['meta']['total_llm_cost_usd']}. -> {out}, {out.with_name('report.md')}")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


def headline(m: dict) -> dict:
    return {"n": m["n"], "decision_accuracy": m["decision"]["decision_accuracy"],
            "route_accuracy": m["decision"]["route_accuracy"],
            "invalid_citation_rate": m["decision"]["invalid_citation_rate"],
            "human_review_recall": m["decision"]["human_routing"]["recall"],
            "fraud_f1": m["fraud"]["fraud_review"]["f1"], "risk_accuracy": m["fraud"]["risk_accuracy"],
            "required_clause_recall": m["rag"]["required_clause_recall"],
            "rule_in_topk_recall_at_3": m["rag"]["rule_in_topk_recall_at_3"],
            "latency_p95_ms": m["operations"]["latency_p95_ms"], "latency_p50_ms": m["operations"]["latency_p50_ms"],
            "cost_mean_usd": m["operations"]["cost_mean_usd"]}


def compact(r: dict) -> dict:
    g, e = r["got"], r["label"]["expected"]
    return {"case_id": r["case_id"], "split": r["split"], "scenario": r["label"]["scenario"],
            "expected": f"{e['decision']}/{e['route']}/{e['risk']}", "got": f"{g['decision']}/{g['route']}/{g['risk']}",
            "correct": all(r["correct"].values()), "blamed_stage": M.blame(r), "status": g["status"],
            "score": g["score"], "latency_ms": r["ops"]["latency_ms"], "cost_usd": r["ops"]["cost_usd"]}


def judge_model(s) -> str:
    return s.judge_model or s.text_fallback


async def build_judge_items(svc, records: list[dict], n: int) -> list[dict]:
    """Our validated explanation, the template-only one and the cited evidence, for n test decisions. Stored in
    results.json so the judge can run later (`--judge-only`), e.g. when a provider's daily quota is reset."""
    from app.domain import Decision
    from app.reasoning.letter import template_explanation

    pool = [r for r in records if r["split"] == "test" and r["got"]["explanation_source"] == "llm"]
    random.Random(11).shuffle(pool)
    items = []
    for r in pool[:n]:
        detail = await svc.db.get_claim(r["claim_id"])
        d = detail.decision
        ev = []
        for c in d.citations:
            e = detail.evidence_store.get(c)
            cl = svc.contract.get(c)
            if e:
                ev.append(f"{c}: {e.claim}")
            elif cl:
                ev.append(f"{c} ({cl.title}): {cl.text}")
        items.append({"case_id": r["case_id"], "ours": d.explanation, "writer": writer_of(r),
                      "template": template_explanation(d if isinstance(d, Decision) else Decision.model_validate(d),
                                                       detail.form.language), "evidence": ev})
    return items


def writer_of(r: dict) -> str | None:
    """The model that wrote the explanation that was kept (the last successful letter call)."""
    calls = [c for c in r["ops"].get("llm_calls", []) if c["agent"] == "letter" and c["ok"]]
    return calls[-1]["model"] if calls else None


async def run_judge(s, items: list[dict]) -> dict | None:
    from app.infra.llm_gateway import LLMGateway

    import judge

    jm = judge_model(s)
    writers = {(w or "").split("/")[-1].split("-")[0] for w in (i.get("writer") for i in items)}
    if not jm or not items or jm.split("/")[-1].split("-")[0] in writers:
        print(f"judge skipped: JUDGE_MODEL ({jm or 'unset'}) must be set and from another provider than the "
              f"writers {sorted(writers)}; run `eval/run_eval.py --judge-only` later with JUDGE_MODEL set")
        return None
    spent: list = []

    async def sink(rec):
        spent.append(rec)

    js = s.model_copy(update={"text_model": jm, "text_fallback": "", "text_reasoning": ""})
    res = await judge.run(LLMGateway(js, sink=sink), items)
    if not res["n"]:
        return res  # every call failed (e.g. quota): the caller does not save it
    res["model"] = jm
    res["writers"] = sorted({i.get("writer") or "?" for i in items})
    res["cost_usd"] = round(sum(x.cost_usd for x in spent), 6)
    print(f"judge ({jm}) on {res['n']} decisions: faithful win rate {res['faithful']['win_rate']} "
          f"{res['faithful']['ci95']}, clearer {res['clearer']['win_rate']} {res['clearer']['ci95']}")
    return res


async def judge_only(a) -> int:
    """Run (or rerun) the judge on the items stored in an existing results.json, then re-render the report."""
    out = Path(a.out)
    res = json.loads(out.read_text())
    if not res.get("judge_items"):
        sys.exit("No judge_items in results.json: run a live evaluation first.")
    sys.path.insert(0, str(ROOT / "backend"))
    from app.config import get_settings

    j = await run_judge(get_settings(), res["judge_items"])
    if j is None or not j["n"]:
        err = next((x.get("error") for x in (j or {}).get("rows", []) if x.get("error")), "")
        print(f"judge not saved: no verdict ({str(err)[:200]})")
        return 1
    res["judge"] = j
    res["meta"]["models"]["judge"] = j["model"]
    res["meta"]["total_llm_cost_usd"] = round(res["meta"]["total_llm_cost_usd"] + j["cost_usd"], 6)
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n")
    import report

    out.with_name("report.md").write_text(report.render(res))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["live", "mock"], default="live")
    ap.add_argument("--split", choices=["dev", "test", "all"], default="all")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-perturb", action="store_true")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--judge-n", type=int, default=20)
    ap.add_argument("--judge-only", action="store_true", help="judge the items stored in --out, then re-render")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--out", default=str(ROOT / "eval" / "results.json"))
    ap.add_argument("--cases", default=str(CASES), help=argparse.SUPPRESS)
    ap.add_argument("--labels", default=str(LABELS), help=argparse.SUPPRESS)
    args = ap.parse_args()
    sys.exit(asyncio.run(judge_only(args) if args.judge_only else main(args)))
