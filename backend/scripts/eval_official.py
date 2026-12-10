"""The 4 official cases (+ demo claim) vs database/synthetic-dataset/expected-results.json.

Uses LLM_MODE from .env (mock by default). In live mode the exact fraud score is not asserted,
only decision, route, risk level and required citations. Writes docs/results/official-cases.json and
docs/results/example-decision.json.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from _harness import app_services, run

ROOT = Path(__file__).resolve().parents[2]


async def main() -> int:
    expected = json.loads((ROOT / "database/synthetic-dataset/expected-results.json").read_text())
    rows, ok_all, out = [], True, []
    async with app_services() as svc:
        mode = svc.settings.llm_mode
        for e in expected:
            c = await run(svc, e["claim_id"])
            d, f = c.decision, c.evidence_store.fraud
            checks = {
                "decision": d.decision == e["coverage_decision"],
                "route": d.route == e["route"],
                "risk": f.risk_level == e["fraud_risk"],
                "citations": set(e["required_citations"]) <= set(d.citations),
            }
            ok = all(checks.values())
            ok_all &= ok
            rows.append((e["claim_id"], f"{d.decision}/{d.route}", f"{e['coverage_decision']}/{e['route']}",
                         f"{f.risk_level} ({f.score:.2f})", e["fraud_risk"], ",".join(x for x in d.citations
                                                                                       if x.startswith("C-")),
                         c.status, c.metrics.latency_ms, c.metrics.cost_usd, "PASS" if ok else "FAIL"))
            out.append({"claim_id": e["claim_id"], "decision": d.decision, "route": d.route,
                        "fraud_score": f.score, "fraud_risk": f.risk_level, "fraud_signals": f.signals,
                        "eligible_amount_eur": d.eligible_amount_eur, "citations": d.citations,
                        "confidence": d.confidence, "needs_human_review": d.needs_human_review,
                        "status": c.status, "explanation": d.explanation, "checks": checks,
                        "latency_ms": c.metrics.latency_ms, "cost_usd": c.metrics.cost_usd})
        calls = await svc.db.llm_calls_all()
        print("LLM calls (agent -> model answered, latency, cost, ok):")
        for c0 in calls:
            print(f"  {c0.claim_id}  {c0.agent:12} {c0.role:6} {c0.model:40} {c0.latency_ms:6} ms  "
                  f"${c0.cost_usd:.6f}  {'ok' if c0.ok else 'FAIL ' + (c0.error or '')[:120]}{' (cache)' if c0.cached else ''}")
    hdr = ("case", "got", "expected", "risk (score)", "exp. risk", "clauses", "status", "ms", "cost $", "")
    widths = [max(len(str(r[i])) for r in rows + [hdr]) for i in range(len(hdr))]
    print(f"LLM_MODE={mode}")
    for r in [hdr] + rows:
        print("  ".join(str(v).ljust(w) for v, w in zip(r, widths)))
    (ROOT / "docs/results/official-cases.json").write_text(json.dumps({"llm_mode": mode, "cases": out}, indent=2) + "\n")
    ex = {k: v for k, v in out[0].items() if k not in ("checks", "latency_ms", "cost_usd")}
    (ROOT / "docs/results/example-decision.json").write_text(json.dumps(ex, indent=2, ensure_ascii=False) + "\n")
    print("ALL PASS" if ok_all else "SOME CASES FAIL")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
