"""Metrics over per-case records (pure functions, no I/O). Every metric in RESULTS_EXPECTATIONS.md (kit, repository root).

A record (built by run_eval.py) holds: label (expected + intermediate values), got (decision, route, risk, score,
signals, status, clauses, citations, errors, issues, evidences), ops (latency, cost, llm calls) and checks
(citation existence and level-3 support, computed by the runner with the backend validator).
"""

from __future__ import annotations

import math
import unicodedata
from collections import Counter, defaultdict

RISKS = ["low", "medium", "high", "unknown"]
STAGES = ["intake", "image", "document", "policy", "consistency", "fraud", "rag", "validator", "arbiter"]


def fold(s: str | None) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().strip()


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    k = max(0, min(len(v) - 1, math.ceil(p / 100 * len(v)) - 1))
    return float(v[k])


def rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": None if p is None else round(p, 4), "recall": None if r is None else round(r, 4),
            "f1": None if f1 is None else round(f1, 4), "tp": tp, "fp": fp, "fn": fn}


def wilson(k: float, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)


# ------------------------------------------------------------------ stage attribution
def stage_checks(rec: dict) -> dict[str, bool]:
    """True = the stage's output matches the expected intermediate value."""
    lab, got = rec["label"], rec["got"]
    inter = lab["intermediate"]
    ev = {e["evidence_id"]: e for e in got["evidences"]}
    codes = {e["code"] for e in got["errors"]}
    out = {"intake": inter["out_of_domain"] == ("out_of_domain" in codes)}
    img_ok = True
    images = [e for e in got["evidences"] if e["source_type"] == "image"]
    for i, ph in enumerate(inter["photos"], 1):
        e = ev.get(f"ev-image-{i:02d}")
        if e is None:
            img_ok = False
            continue
        a = e["attributes"]
        if bool(a.get("damage")) != bool(ph["damage"]):
            img_ok = False
        if ph.get("severity") and a.get("severity") != ph["severity"]:
            img_ok = False
    if not inter["photos"] and images:
        img_ok = False
    out["image"] = img_ok
    est = inter["estimate"]
    amount = ev.get("ev-pdf-estimate-amount", {}).get("attributes", {}).get("amount_eur")
    out["document"] = (amount is None) if est is None else (amount is not None and abs(amount - est["amount"]) < 0.01)
    valid = ev.get("ev-policy-validity", {}).get("attributes", {}).get("valid_on_incident_date")
    out["policy"] = valid == inter["policy_valid"]
    out["consistency"] = got["consistency"] == inter["consistency"]
    out["fraud"] = got["risk"] == inter["risk"]
    out["rag"] = set(lab["expected"]["required_clauses"]) <= set(got["clauses"])
    out["validator"] = got["status"] != "citation_invalid"
    return out


def blame(rec: dict) -> str | None:
    """First stage (pipeline order) whose output deviates, for a case whose decision or route is wrong."""
    if rec["correct"]["decision"] and rec["correct"]["route"]:
        return None
    checks = stage_checks(rec)
    for s in STAGES[:-1]:
        if not checks[s]:
            return s
    return "arbiter"


# ------------------------------------------------------------------ main metrics
def compute(records: list[dict], thresholds: dict) -> dict:
    n = len(records)
    if n == 0:
        return {"n": 0}
    exp = [r["label"]["expected"] for r in records]
    got = [r["got"] for r in records]

    # decision and routing
    dec_ok = sum(r["correct"]["decision"] for r in records)
    route_ok = sum(r["correct"]["route"] for r in records)
    human_tp = sum(e["route"] != "automatic" and g["route"] != "automatic" for e, g in zip(exp, got))
    human_fp = sum(e["route"] == "automatic" and g["route"] != "automatic" for e, g in zip(exp, got))
    human_fn = sum(e["route"] != "automatic" and g["route"] == "automatic" for e, g in zip(exp, got))
    auto_tp = sum(e["route"] == "automatic" and g["route"] == "automatic" for e, g in zip(exp, got))
    amount_ok = [abs((g["eligible_amount_eur"] or 0) - (e["eligible_amount_eur"] or 0)) < 0.01
                 and (g["eligible_amount_eur"] is None) == (e["eligible_amount_eur"] is None)
                 for e, g in zip(exp, got) if g["decision"] == e["decision"]]
    decision = {
        "decision_accuracy": rate(dec_ok, n), "route_accuracy": rate(route_ok, n),
        "eligible_amount_accuracy": rate(sum(amount_ok), len(amount_ok)),
        "human_routing": prf(human_tp, human_fp, human_fn),
        "automatic_routing": prf(auto_tp, human_fn, human_fp),
        "abstention_rate": rate(sum(g["decision"] == "undetermined" for g in got), n),
        "human_review_rate": rate(sum(g["route"] != "automatic" for g in got), n),
        "expected_human_review_rate": rate(sum(e["route"] != "automatic" for e in exp), n),
        "invalid_citation_rate": rate(sum(not r["checks"]["citations_valid"] for r in records), n),
        "decision_confusion": confusion([e["decision"] for e in exp], [g["decision"] for g in got],
                                        ["covered", "not_covered", "undetermined"]),
        "route_confusion": confusion([e["route"] for e in exp], [g["route"] for g in got],
                                     ["automatic", "human_review", "fraud_review"]),
    }

    # fraud (rule score)
    f_tp = sum(e["route"] == "fraud_review" and g["route"] == "fraud_review" for e, g in zip(exp, got))
    f_fp = sum(e["route"] != "fraud_review" and g["route"] == "fraud_review" for e, g in zip(exp, got))
    f_fn = sum(e["route"] == "fraud_review" and g["route"] != "fraud_review" for e, g in zip(exp, got))
    hist = [0] * 10
    for g in got:
        if g["risk"] != "unknown":
            hist[min(9, int(g["score"] * 10))] += 1
    fps = [r for r in records if r["label"]["expected"]["risk"] != r["got"]["risk"]
           and RISKS.index(r["got"]["risk"]) > RISKS.index(r["label"]["expected"]["risk"]) and r["got"]["risk"] != "unknown"]
    fns = [r for r in records if r["label"]["expected"]["risk"] != r["got"]["risk"] and r not in fps]
    fraud = {
        "fraud_review": prf(f_tp, f_fp, f_fn),
        "risk_accuracy": rate(sum(e["risk"] == g["risk"] for e, g in zip(exp, got)), n),
        "risk_confusion": confusion([e["risk"] for e in exp], [g["risk"] for g in got], RISKS),
        "score_histogram": {"bins": [round(i / 10, 1) for i in range(11)], "counts": hist,
                            "unknown": sum(g["risk"] == "unknown" for g in got)},
        "thresholds": thresholds,
        "signal_accuracy": rate(sum(set(r["label"]["intermediate"]["signals"]) == set(r["got"]["signals"])
                                    for r in records), n),
        "false_positives": [example(r) for r in fps[:5]],
        "false_negatives": [example(r) for r in fns[:5]],
    }

    # extraction and evidence
    fields = defaultdict(lambda: [0, 0])  # field -> [correct, total]
    for r in records:
        inter = r["label"]["intermediate"]
        ev = {e["evidence_id"]: e["attributes"] for e in r["got"]["evidences"]}
        est = inter["estimate"]
        if est:
            for f, eid, key, want in (("estimate_amount", "ev-pdf-estimate-amount", "amount_eur", est["amount"]),
                                      ("estimate_date", "ev-pdf-estimate-date", "estimate_date", est["date"]),
                                      ("estimate_zone", "ev-pdf-estimate-zone", "zone", est["zone"])):
                if want is None:
                    continue
                v = ev.get(eid, {}).get(key)
                ok = (v is not None and abs(float(v) - want) < 0.01) if f == "estimate_amount" else fold(str(v)) == fold(want)
                fields[f][0] += ok
                fields[f][1] += 1
        for i, ph in enumerate(inter["photos"], 1):
            a = ev.get(f"ev-image-{i:02d}")
            fields["photo_damage"][0] += a is not None and bool(a.get("damage")) == ph["damage"]
            fields["photo_damage"][1] += 1
            if ph.get("severity"):
                fields["photo_severity"][0] += a is not None and a.get("severity") == ph["severity"]
                fields["photo_severity"][1] += 1
    cites = sum(r["checks"]["n_citations"] for r in records)
    extraction = {
        "field_exact_match": {f: {"accuracy": rate(c, t), "n": t} for f, (c, t) in sorted(fields.items())},
        "citations_total": cites,
        "citations_exist_rate": rate(sum(r["checks"]["n_citations_exist"] for r in records), cites),
        "citations_supported_rate": rate(sum(r["checks"]["n_citations_supported"] for r in records), cites),
        "schema_errors": sum(r["got"]["schema_rejections"] for r in records),
        "regenerations": sum(r["got"]["regenerations"] for r in records),
        "explanation_from_llm_rate": rate(sum(r["got"]["explanation_source"] == "llm" for r in records), n),
    }

    # RAG: required clauses retrieved (k = clauses handed to the arbiter) and cited
    by_s = defaultdict(list)
    for r in records:
        req = set(r["label"]["expected"]["required_clauses"])
        by_s[r["label"]["scenario"]].append((len(req & set(r["got"]["clauses"])) / len(req),
                                             len(req & set(r["got"]["citations"])) / len(req),
                                             r["got"]["rag_recall_at_k"]))
    allv = [x for v in by_s.values() for x in v]
    rag = {
        "required_clause_recall": round(sum(x[0] for x in allv) / len(allv), 4),
        "required_clause_cited": round(sum(x[1] for x in allv) / len(allv), 4),
        "rule_in_topk_recall_at_3": round(sum(x[2] for x in allv if x[2] is not None)
                                          / max(1, sum(x[2] is not None for x in allv)), 4),
        "per_scenario": {s: {"n": len(v), "required_clause_recall": round(sum(x[0] for x in v) / len(v), 4),
                             "rule_in_topk_recall_at_3": round(sum(x[2] for x in v if x[2] is not None)
                                                               / max(1, sum(x[2] is not None for x in v)), 4)}
                         for s, v in sorted(by_s.items())},
    }

    # errors per stage
    blames = Counter(b for b in (blame(r) for r in records) if b)
    stage_ok = defaultdict(lambda: [0, 0])
    for r in records:
        for s, ok in stage_checks(r).items():
            stage_ok[s][0] += ok
            stage_ok[s][1] += 1
    stages = {"wrong_cases": sum(blames.values()),
              "blamed_stage": {s: blames.get(s, 0) for s in STAGES},
              "stage_agreement": {s: rate(*stage_ok[s]) for s in STAGES if s in stage_ok}}

    # operations
    lat = [r["ops"]["latency_ms"] for r in records]
    cost = [r["ops"]["cost_usd"] for r in records]
    calls = [c for r in records for c in r["ops"]["llm_calls"]]
    agents = defaultdict(list)
    for c in calls:
        agents[c["agent"]].append(c)
    per_agent = {}
    for a, cs in sorted(agents.items()):
        live = [c["latency_ms"] for c in cs if not c["cached"] and c["ok"]]
        per_agent[a] = {"calls": len(cs), "cached": sum(c["cached"] for c in cs),
                        "failure_rate": rate(sum(not c["ok"] for c in cs), len(cs)),
                        "fallback_rate": rate(sum(c.get("fallback", False) for c in cs if c["ok"]),
                                              sum(c["ok"] for c in cs)),
                        "latency_mean_ms": round(sum(live) / len(live)) if live else None,
                        "latency_p50_ms": pct(live, 50) if live else None,
                        "latency_p95_ms": pct(live, 95) if live else None,
                        "cost_usd": round(sum(c["cost_usd"] for c in cs), 6)}
    ops = {"latency_mean_ms": round(sum(lat) / n), "latency_p50_ms": pct(lat, 50), "latency_p95_ms": pct(lat, 95),
           "cost_mean_usd": round(sum(cost) / n, 6), "cost_p95_usd": round(pct(cost, 95), 6),
           "cost_total_usd": round(sum(cost), 6), "llm_calls": len(calls),
           "cache_hit_rate": rate(sum(c["cached"] for c in calls), len(calls)),
           "fallback_rate": rate(sum(c.get("fallback", False) for c in calls if c["ok"]), sum(c["ok"] for c in calls)),
           "per_agent": per_agent}

    return {"n": n, "decision": decision, "fraud": fraud, "extraction": extraction, "rag": rag, "stages": stages,
            "operations": ops, "per_scenario": per_scenario(records)}


def confusion(expected: list[str], got: list[str], labels: list[str]) -> dict:
    m = {e: {g: 0 for g in labels} for e in labels}
    for e, g in zip(expected, got):
        if e in m and g in m[e]:
            m[e][g] += 1
    return {"labels": labels, "rows_expected_cols_got": [[m[e][g] for g in labels] for e in labels]}


def example(r: dict) -> dict:
    g = r["got"]
    return {"case_id": r["case_id"], "scenario": r["label"]["scenario"],
            "expected": f"{r['label']['expected']['route']} / risk {r['label']['expected']['risk']}",
            "got": f"{g['route']} / risk {g['risk']} ({g['score']:.2f})", "signals": g["signals"],
            "why": "; ".join(g["issues"][:3]) or "; ".join(e["message"] for e in g["errors"][:2]) or "-"}


def per_scenario(records: list[dict]) -> dict:
    by = defaultdict(list)
    for r in records:
        by[r["label"]["scenario"]].append(r)
    return {s: {"n": len(v), "decision_accuracy": rate(sum(x["correct"]["decision"] for x in v), len(v)),
                "route_accuracy": rate(sum(x["correct"]["route"] for x in v), len(v))} for s, v in sorted(by.items())}


def perturbation_summary(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    expl = [r for r in rows if r["explained"] is not None]
    hum = [r for r in rows if r["should_route_human"] is not None]
    by = defaultdict(list)
    for r in rows:
        by[r["kind"]].append(r)
    return {
        "n": len(rows),
        "explained_rate": rate(sum(r["explained"] for r in expl), len(expl)),
        "usable_state_rate": rate(sum(r["usable"] for r in rows), len(rows)),
        "routed_correctly_rate": rate(sum(r["routed_ok"] for r in hum), len(hum)),
        "per_kind": {k: {"n": len(v), "explained": rate(sum(bool(x["explained"]) for x in v),
                                                         sum(x["explained"] is not None for x in v)),
                         "usable": rate(sum(x["usable"] for x in v), len(v)),
                         "routed_correctly": rate(sum(x["routed_ok"] for x in v if x["should_route_human"] is not None),
                                                  sum(x["should_route_human"] is not None for x in v))}
                     for k, v in sorted(by.items())},
        "failures": [r for r in rows if not r["usable"] or r["routed_ok"] is False or r["explained"] is False][:10],
    }


def dev_vs_test(dev: dict, test: dict) -> list[dict]:
    def g(m, path):
        for k in path:
            m = (m or {}).get(k)
        return m

    rows = []
    for name, path in (("Decision accuracy", ["decision", "decision_accuracy"]),
                       ("Route accuracy", ["decision", "route_accuracy"]),
                       ("Human-review recall", ["decision", "human_routing", "recall"]),
                       ("Fraud-review F1", ["fraud", "fraud_review", "f1"]),
                       ("Risk-level accuracy", ["fraud", "risk_accuracy"]),
                       ("Required clause recall", ["rag", "required_clause_recall"]),
                       ("Invalid-citation rate", ["decision", "invalid_citation_rate"])):
        d, t = g(dev, path), g(test, path)
        gap = None if d is None or t is None else round((d - t) * 100, 1)
        rows.append({"metric": name, "dev": d, "test": t, "gap_points": gap,
                     "flag": gap is not None and abs(gap) > 10})
    return rows
