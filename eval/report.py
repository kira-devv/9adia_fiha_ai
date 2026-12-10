"""Render eval/results.json as eval/report.md (protocol, tables, dev vs test, examples, limits)."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def p(x, digits: int = 1) -> str:
    return "–" if x is None else f"{x * 100:.{digits}f} %"


def num(x, unit: str = "") -> str:
    return "–" if x is None else f"{x:,}{unit}".replace(",", " ")


def table(head: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def confusion_md(c: dict, what: str) -> str:
    labels = c["labels"]
    rows = [[f"**{e}**"] + c["rows_expected_cols_got"][i] for i, e in enumerate(labels)]
    return table([f"expected \\ got ({what})"] + labels, rows)


def render(r: dict) -> str:
    m, h = r["meta"], r["headline"]
    sp = r["splits"]
    hs = m["headline_split"]
    main = sp[hs]
    L = ["# VeriClaim evaluation report\n",
         (f"Generated {m['date']} from commit `{m['git_commit']}`, **{m['mode']} mode**, split `{m['split']}` "
          f"({m['n_cases']} cases). Headline numbers are on the **{hs}** split. "
          "Machine-readable: `eval/results.json`.\n")]

    L.append("## Protocol\n")
    L.append(
        "- **Cases**: `eval/gen_cases.py` generates synthetic claims from 24 hand-written scenario templates (clean "
        "collisions EN/FR, amount ratios ×0.8/×1.2/×2/×4, estimate dated before/same day/after, missing or unreadable "
        "estimate, no photo, undamaged photo, zone mismatch, mechanical failure, missing coverage, incident before/after "
        "the policy, theft, glass, other, out-of-domain text, second claim on the same policy, prompt injection in the "
        "estimate, real VehiDE photos). Each template carries its expected answer and expected intermediate values, "
        "written by hand from the contract clauses; the generator never imports the backend "
        "(`backend/tests/test_eval_bench.py`).\n"
        f"- **Split**: 60 % dev (tuning) / 40 % test (frozen). Seed and size: `{m.get('seed_and_n')}`. Test split "
        f"SHA-256 `{(m.get('test_split_sha256') or '–')[:16]}…` (`eval/test_split.sha256`); the runner refuses a "
        "changed test split. VehiDE cases stay in dev so the test split can be rebuilt without the dataset. Only 10 "
        "dev example cases are committed (`eval/cases/`); the rest is regenerated from the seed.\n"
        "- **Runner**: `eval/run_eval.py` posts every case to the real API (`POST /api/claims`, ASGI client, temp "
        "SQLite DB), reads the claim detail and the SSE stream, then one perturbation per test case.\n"
        f"- **Models**: `{json.dumps(m['models'])}`.\n"
        f"- **Run**: {m['wall_time_s']} s wall time, total LLM cost ${m['total_llm_cost_usd']} "
        "(cached calls cost $0).\n")

    L.append("## Headline\n")
    L.append(table(["Metric", "Value"], [
        ["Decision accuracy", p(h["decision_accuracy"])], ["Route accuracy", p(h["route_accuracy"])],
        ["Invalid-citation rate (target 0 %)", p(h["invalid_citation_rate"])],
        ["Human-review recall (ambiguous/risky cases sent to a human)", p(h["human_review_recall"])],
        ["Fraud-review F1 (few, easy positives: see Fraud risk)", "–" if h["fraud_f1"] is None else f"{h['fraud_f1']:.2f}"],
        ["Risk-level accuracy", p(h["risk_accuracy"])],
        ["Required clause recall (clauses given to the arbiter)", p(h["required_clause_recall"])],
        ["Rule clauses in retrieval top-3 (recall@3)", p(h["rule_in_topk_recall_at_3"])],
        ["Latency p50 / p95 per claim", f"{h['latency_p50_ms'] / 1000:.1f} s / {h['latency_p95_ms'] / 1000:.1f} s"],
        ["Cost per claim (mean)", f"${h['cost_mean_usd']:.5f}"],
        ["Judge win rate, faithfulness (ours vs template)",
         judge_line(r.get("judge"), "faithful") if r.get("judge") or not r.get("judge_items") else "pending (make judge)"],
    ]))

    d = main["decision"]
    L.append(f"## Decision and routing ({hs})\n")
    L.append(table(["Metric", "Value"], [
        ["Decision accuracy", p(d["decision_accuracy"])], ["Route accuracy", p(d["route_accuracy"])],
        ["Eligible amount correct (when decision correct)", p(d["eligible_amount_accuracy"])],
        ["Human routing precision / recall", f"{p(d['human_routing']['precision'])} / {p(d['human_routing']['recall'])}"],
        ["Automatic routing precision / recall",
         f"{p(d['automatic_routing']['precision'])} / {p(d['automatic_routing']['recall'])}"],
        ["Abstention rate (undetermined)", p(d["abstention_rate"])],
        ["Human-review rate (got / expected)", f"{p(d['human_review_rate'])} / {p(d['expected_human_review_rate'])}"],
        ["Invalid-citation rate", p(d["invalid_citation_rate"])],
    ]))
    L.append(confusion_md(d["route_confusion"], "route"))
    L.append(confusion_md(d["decision_confusion"], "decision"))

    f = main["fraud"]
    fr = f["fraud_review"]
    L.append(f"## Fraud risk (rule score, {hs})\n")
    L.append(f"Positive class: route `fraud_review`. Precision {p(fr['precision'])}, recall {p(fr['recall'])}, "
             f"F1 {fr['f1'] if fr['f1'] is not None else '–'} (tp {fr['tp']}, fp {fr['fp']}, fn {fr['fn']}). "
             f"Thresholds: {f['thresholds']}. Risk-level accuracy {p(f['risk_accuracy'])}; exact signal set "
             f"{p(f['signal_accuracy'])}.\n")
    npos = fr["tp"] + fr["fn"]
    L.append(f"**Read this F1 with care.** The {hs} split has only {npos} expected fraud-review case(s), and all of them "
             f"come from one template with two large planted contradictions (claimed amount ×4 and an estimate dated "
             f"days before the incident). The score is code over extracted facts, so on these cases F1 mainly checks "
             f"that the amounts and dates were read correctly; it says nothing about subtle or real fraud. Harder, "
             f"near-threshold cases are reported separately below (dev only).\n")
    L.append(confusion_md(f["risk_confusion"], "risk level"))
    hist = f["score_histogram"]
    L.append("Score distribution (risk not `unknown`):\n")
    L.append(table(["Score bin", "Claims"], [[f"{hist['bins'][i]:.1f}–{hist['bins'][i + 1]:.1f}", c]
                                            for i, c in enumerate(hist["counts"])] + [["unknown (not assessed)",
                                                                                       hist["unknown"]]]))
    for title, key in (("False positives (risk higher than expected)", "false_positives"),
                       ("False negatives (risk lower than expected)", "false_negatives")):
        L.append(f"**{title}** ({len(f[key])} shown)\n")
        L.append(table(["Case", "Scenario", "Expected", "Got", "Signals", "Why"],
                       [[x["case_id"], x["scenario"], x["expected"], x["got"], ", ".join(x["signals"]) or "–",
                         x["why"][:160]] for x in f[key]]) if f[key] else "None.\n")

    e = main["extraction"]
    L.append(f"## Extraction and evidence ({hs})\n")
    L.append(table(["Field", "Exact match", "n"], [[k, p(v["accuracy"]), v["n"]]
                                                  for k, v in e["field_exact_match"].items()]))
    L.append(f"Citations: {e['citations_total']}, existing {p(e['citations_exist_rate'])}, supported at validator "
             f"level 3 {p(e['citations_supported_rate'])}. Schema errors (invalid LLM JSON, retried): "
             f"{e['schema_errors']}. Explanation regenerations: {e['regenerations']}. Explanations written by the "
             f"LLM (not the template): {p(e['explanation_from_llm_rate'])}.\n")

    g = main["rag"]
    L.append(f"## RAG ({hs})\n")
    L.append(f"Required clauses (labels) found among the clauses given to the arbiter: "
             f"{p(g['required_clause_recall'])}; cited by the decision: {p(g['required_clause_cited'])}. Rule clauses "
             f"in the hybrid retrieval top-3: {p(g['rule_in_topk_recall_at_3'])}.\n")
    L.append(table(["Scenario", "n", "Required clause recall", "Rule clauses in top-3"],
                   [[s, v["n"], p(v["required_clause_recall"]), p(v["rule_in_topk_recall_at_3"])]
                    for s, v in g["per_scenario"].items()]))

    st = main["stages"]
    L.append(f"## Errors per stage ({hs})\n")
    L.append(f"{st['wrong_cases']} cases have a wrong decision or route. Each is attributed to the first stage (in "
             "pipeline order) whose output differs from the expected intermediate value in the labels.\n")
    L.append(table(["Stage", "Wrong cases attributed", "Stage output agrees with labels"],
                   [[s, st["blamed_stage"].get(s, 0), p(st["stage_agreement"].get(s))] for s in st["blamed_stage"]]))

    o = main["operations"]
    L.append(f"## Operations ({hs})\n")
    L.append(f"Latency per claim: mean {o['latency_mean_ms'] / 1000:.1f} s, p50 {o['latency_p50_ms'] / 1000:.1f} s, "
             f"p95 {o['latency_p95_ms'] / 1000:.1f} s. Cost per claim: mean ${o['cost_mean_usd']:.5f}, p95 "
             f"${o['cost_p95_usd']:.5f}, total ${o['cost_total_usd']:.4f}. LLM calls {o['llm_calls']}, cache hits "
             f"{p(o['cache_hit_rate'])}, answered by the fallback provider {p(o['fallback_rate'])}.\n")
    L.append(table(["Agent", "Calls", "Cached", "Failure rate", "Fallback rate", "p50 (ms)", "p95 (ms)", "Cost ($)"],
                   [[a, v["calls"], v["cached"], p(v["failure_rate"]), p(v["fallback_rate"]),
                     num(v["latency_p50_ms"]), num(v["latency_p95_ms"]), f"{v['cost_usd']:.5f}"]
                    for a, v in o["per_agent"].items()]))

    pt = r.get("perturbations") or {}
    L.append("## Perturbations\n")
    if pt.get("n"):
        L.append(f"{pt['n']} perturbed runs (one per test case). Explained the failure: {p(pt['explained_rate'])}; "
                 f"usable state (status set, partial EvidenceStore kept, `done` sent, letter): "
                 f"{p(pt['usable_state_rate'])}; routed correctly: {p(pt['routed_correctly_rate'])}.\n")
        L.append(table(["Perturbation", "n", "Explained", "Usable state", "Routed correctly"],
                       [[k, v["n"], p(v["explained"]), p(v["usable"]), p(v["routed_correctly"])]
                        for k, v in pt["per_kind"].items()]))
    else:
        L.append("Not run.\n")

    L.append("## Dev vs test\n")
    if r.get("dev_vs_test"):
        L.append(table(["Metric", "Dev", "Test", "Gap (points)", "Flag (> 10)"],
                       [[x["metric"], p(x["dev"]), p(x["test"]), "–" if x["gap_points"] is None else x["gap_points"],
                         "**yes**" if x["flag"] else "no"] for x in r["dev_vs_test"]]))
    else:
        L.append("Only one split was run.\n")

    L.append("## Per scenario\n")
    rows = []
    for spn, mm in sp.items():
        for s, v in mm["per_scenario"].items():
            rows.append([spn, s, v["n"], p(v["decision_accuracy"]), p(v["route_accuracy"])])
    L.append(table(["Split", "Scenario", "n", "Decision", "Route"], rows))

    j = r.get("judge")
    L.append("## LLM judge (comparative)\n")
    if j:
        L.append(f"Judge `{j['model']}` (another provider than the writer) compared our validated LLM explanation with "
                 f"the template-only one on {j['n']} test decisions, in random order, with the cited evidence. "
                 f"Faithfulness: {judge_line(j, 'faithful')}. Clarity: {judge_line(j, 'clearer')}. Ties count as "
                 f"half a win; intervals are Wilson 95 %. The judge never changes a decision. Cost ${j['cost_usd']}.\n")
    elif r.get("judge_items"):
        L.append(f"**Pending.** {len(r['judge_items'])} test decisions (our explanation and the template one, with their "
                 f"evidence) are stored in results.json. The judge must be another provider than the writer, and its "
                 f"free-tier daily quota was used up on the day of the run: `make judge` runs it.\n")
    else:
        L.append("Not run (mock mode or --no-judge).\n")

    for key, title in (("vision", "Vision on VehiDE"), ("fraud_tabular", "Tabular fraud model (Kaggle)"),
                       ("orchestration", "Orchestration latency"),
                       ("fraud_hard", "Harder fraud cases (dev only, next to the thresholds)")):
        if r.get(key) and r[key].get("report_md"):
            L.append(f"## {title}\n\n{r[key]['report_md']}\n")

    L.append("## Limits\n")
    L.append(
        "- Synthetic claims from hand-written templates: the labels encode the contract and our routing policy (one "
        "contradiction → human review, several → fraud review). They measure whether the system applies that policy "
        "on varied inputs, not whether the policy is right for real claims.\n"
        "- Generated photos are drawings; only the dev split has real (VehiDE) photos. Vision on real photos is "
        "measured separately (Vision section).\n"
        "- One run per case; live model answers vary between runs and are cached afterwards (reruns replay them).\n"
        "- The fraud labels are routing labels on synthetic contradictions, not confirmed fraud.\n"
        "- Small test split: per-scenario numbers rest on 1–5 cases each.\n"
        "- Audio and real customer data are not covered.\n")
    return "\n".join(L)


def judge_line(j: dict | None, crit: str) -> str:
    if not j or not j.get(crit) or j[crit]["win_rate"] is None:
        return "–"
    ci = j[crit]["ci95"]
    return f"{j[crit]['win_rate'] * 100:.0f} % (95 % CI {ci[0] * 100:.0f}–{ci[1] * 100:.0f} %, n={j['n']}, ties {j[crit]['ties']})"


if __name__ == "__main__":
    src = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("results.json"))
    src.with_name("report.md").write_text(render(json.loads(src.read_text())))
