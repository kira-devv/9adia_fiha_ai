"""Harder fraud cases: one signal, or two weak ones, with amounts and dates right next to the thresholds.

    python eval/fraud_hard.py [--mode mock|live]

The main bench's fraud-review positives all come from one template with two large planted signals (claimed amount x4
and an estimate dated days before the incident), so its fraud-review F1 says little. These 10 cases sit at the edges:
amount ratio 1.45 / 1.55 / 1.6 around AMOUNT_RATIO = 1.5, an estimate dated one day before the incident, and one
weak signal plus a prior claim, whose noisy-OR scores land just under or just over FRAUD_HIGH_THRESHOLD = 0.60.

Expected answers come from the written rules (consistency checks, noisy-OR weights, thresholds), never from a run.
The cases are written to eval/cases_hard/ (git-ignored, regenerated with a fixed seed), all in the dev split; the
frozen test split and its hash are untouched. Results go to the "fraud_hard" section of eval/results.json.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_cases import ROOT, Template, build_case, exp

OUT = ROOT / "eval" / "cases_hard"
LABELS = OUT / "labels.jsonl"
SEED = 4242
HR_MED = exp("undetermined", "human_review", "medium", ["C-04"], "needs_human_review")
FR_HIGH = exp("undetermined", "fraud_review", "high", ["C-04"], "needs_human_review")
COVERED = exp("covered", "automatic", "low", ["C-01", "C-05"], "ok")

# (template, expected noisy-OR score from fraud.WEIGHTS with BASE 0.12, why it is hard)
HARD = [
    (Template("ratio_1_45_no_signal", 2, "collision", COVERED, "consistent", claimed_ratio=1.45),
     0.12, "amount 45 % above the estimate: just under the 1.5 ratio, no signal"),
    (Template("ratio_1_55_alone", 2, "collision", HR_MED, "inconsistent", signals=["amount_mismatch"],
              claimed_ratio=1.55, should_route_human=True),
     0.428, "ratio 1.55: just over 1.5, one signal, medium"),
    (Template("estimate_1_day_early", 2, "collision", HR_MED, "inconsistent", signals=["estimate_before_incident"],
              estimate_offset=(-1, -1), should_route_human=True),
     0.56, "estimate dated one day before the incident, one signal, medium"),
    (Template("ratio_1_6_and_prior_claim", 2, "collision", HR_MED, "inconsistent",
              signals=["amount_mismatch", "prior_claims_same_policy"], claimed_ratio=1.6, prior_claim=True,
              should_route_human=True),
     0.514, "small amount gap + a prior claim: two weak signals, still medium"),
    (Template("estimate_1_day_early_and_prior_claim", 2, "collision", FR_HIGH, "inconsistent",
              signals=["estimate_before_incident", "prior_claims_same_policy"], estimate_offset=(-1, -1),
              prior_claim=True, should_route_human=True),
     0.626, "one-day-early estimate + a prior claim: 0.626, just over the 0.60 fraud-review threshold"),
]


def generate() -> list[dict]:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    rng = random.Random(SEED)
    labels, policies, idx = [], [], 9000
    for t, score, why in HARD:
        for _ in range(t.weight):
            idx += 1
            label, pol = build_case(t, idx, rng, OUT, [])
            label.update(split="dev", hard={"expected_score": score, "why": why})
            labels.append(label)
            policies.append(pol)
    (OUT / "policies.json").write_text(json.dumps(policies, indent=2) + "\n")
    (OUT / ".gitignore").write_text("*\n")
    LABELS.write_text("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in labels))
    return labels


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mode", choices=["mock", "live"], default="mock")
    a = ap.parse_args()
    labels = {x["case_id"]: x for x in generate()}
    raw = OUT / "results.json"
    subprocess.run([sys.executable, str(ROOT / "eval" / "run_eval.py"), "--mode", a.mode, "--split", "dev",
                    "--no-perturb", "--no-judge", "--concurrency", "1", "--cases", str(OUT), "--labels", str(LABELS),
                    "--out", str(raw)], check=True)
    run = json.loads(raw.read_text())
    m = run["splits"]["dev"]
    fr = m["fraud"]["fraud_review"]
    rows, risk_ok, route_ok = [], 0, 0
    for c in run["cases"]:
        lab = labels[c["case_id"]]
        e, (_gd, groute, grisk) = lab["expected"], c["got"].split("/")
        risk_ok += grisk == e["risk"]
        route_ok += groute == e["route"]
        rows.append([c["case_id"], lab["scenario"], f"{lab['hard']['expected_score']:.3f}", f"{c['score']:.3f}",
                     f"{e['route']} / {e['risk']}", f"{groute} / {grisk}", "yes" if c["correct"] else "no"])
    n = len(rows)
    head = ["Case", "Scenario", "Expected score", "Score", "Expected route / risk", "Got route / risk", "Correct"]
    note = (f"{n} dev-only cases next to the thresholds (amount ratio around 1.5, estimate one day early, weak "
            f"signal + prior claim around the 0.60 fraud-review line), {a.mode} mode, not part of the frozen test "
            f"split. Expected answers come from the written rules. In mock mode the documents are read by a "
            f"deterministic parser, so this checks the rule arithmetic at the edges, not the model's reading.")
    pct = lambda x: f"{x * 100:.0f} %"  # noqa: E731
    section = {
        "mode": a.mode, "n": n, "fraud_review": fr, "route_accuracy": round(route_ok / n, 4),
        "risk_accuracy": round(risk_ok / n, 4), "rows": rows,
        "report_md": (note + "\n\n" + f"Fraud-review precision {fr['precision']}, recall {fr['recall']}, F1 "
                      f"{fr['f1']} (tp {fr['tp']}, fp {fr['fp']}, fn {fr['fn']}); route accuracy "
                      f"{pct(route_ok / n)}; risk-level accuracy {pct(risk_ok / n)}.\n\n"
                      + "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n"
                      + "".join("| " + " | ".join(r) + " |\n" for r in rows)),
        "dashboard": {"note": note, "headline": [["Fraud-review F1", str(fr["f1"])],
                                                 ["Route accuracy", pct(route_ok / n)],
                                                 ["Risk accuracy", pct(risk_ok / n)], ["Cases", str(n)]],
                      "tables": [{"title": "Cases next to the thresholds", "head": head, "rows": rows}]},
    }
    res_path = ROOT / "eval" / "results.json"
    results = json.loads(res_path.read_text())
    results["fraud_hard"] = section
    res_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    import report

    res_path.with_name("report.md").write_text(report.render(results))
    print(section["report_md"])


if __name__ == "__main__":
    main()
