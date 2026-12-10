"""Tabular fraud model on the Kaggle "Vehicle Insurance Claim Fraud Detection" data (shivamb, CC0).

    python eval/fraud_tabular.py [--csv database/fraud/fraud_oracle.csv] [--seed 2026] [--no-lgbm]

Only features that VeriClaim can derive from its own claims are used (see FEATURES): days from policy start to the
accident and to the claim, prior claims on the policy, base policy (from the coverages), deductible, weekday of the
accident and of the claim, and the delay between them. Fault, vehicle, driver and agent fields are not used: our claim
form does not collect them.

Protocol: stratified 60 / 20 / 20 train / validation / test split (seeded). Logistic regression (one-hot, balanced
class weights, C chosen on validation PR-AUC); LightGBM as a comparison when installed. The decision threshold is
chosen on validation (max F1), then precision, recall, F1, PR-AUC and the confusion matrix are reported on test.
The winner by validation PR-AUC is reported; the runtime ships logistic-regression coefficients only (plain JSON,
backend/app/models/fraud_tabular.json), so neither scikit-learn nor LightGBM is needed in the backend.
Writes the "fraud_tabular" section of eval/results.json.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_OUT = ROOT / "backend" / "app" / "models" / "fraud_tabular.json"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
CATEGORICAL = {
    "Days_Policy_Accident": ["none", "1 to 7", "8 to 15", "15 to 30", "more than 30"],
    "Days_Policy_Claim": ["none", "1 to 7", "8 to 15", "15 to 30", "more than 30"],
    "PastNumberOfClaims": ["none", "1", "2 to 4", "more than 4"],
    "BasePolicy": ["Collision", "All Perils", "Liability"],
    "DayOfWeek": DAYS,
    "DayOfWeekClaimed": DAYS,
    "ClaimDelay": ["same week", "1 to 2 weeks", "3 to 4 weeks", "more than 4 weeks"],
}
NUMERIC = {"Deductible": (300.0, 700.0)}  # clipped to the dataset's range, then scaled to [0, 1]
FEATURES = list(CATEGORICAL) + list(NUMERIC)


def claim_delay(r: dict) -> str | None:
    """Weeks between the accident (Month, WeekOfMonth) and the claim (MonthClaimed, WeekOfMonthClaimed)."""
    if r["MonthClaimed"] not in MONTHS or r["Month"] not in MONTHS:
        return None
    months = (MONTHS.index(r["MonthClaimed"]) - MONTHS.index(r["Month"])) % 12
    weeks = months * 4 + int(r["WeekOfMonthClaimed"]) - int(r["WeekOfMonth"])
    return ("same week" if weeks <= 0 else "1 to 2 weeks" if weeks <= 2 else "3 to 4 weeks" if weeks <= 4
            else "more than 4 weeks")


def load(csv_path: Path) -> tuple[list[dict], list[int]]:
    rows, y = [], []
    with csv_path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            x = {k: r[k] for k in CATEGORICAL if k in r}
            x["ClaimDelay"] = claim_delay(r)
            x["Deductible"] = float(r["Deductible"])
            if x["DayOfWeekClaimed"] not in DAYS or x["ClaimDelay"] is None:
                continue  # a handful of rows have "0" as the claim weekday/month
            rows.append(x)
            y.append(int(r["FraudFound_P"]))
    return rows, y


def encode(x: dict) -> list[float]:
    """One-hot (first level of each categorical = reference, dropped) + scaled numerics. Same code as the runtime."""
    v = []
    for k, levels in CATEGORICAL.items():
        v += [1.0 if x[k] == lv else 0.0 for lv in levels[1:]]
    for k, (lo, hi) in NUMERIC.items():
        v.append((min(max(x[k], lo), hi) - lo) / (hi - lo))
    return v


def names() -> list[str]:
    return [f"{k}={lv}" for k, levels in CATEGORICAL.items() for lv in levels[1:]] + list(NUMERIC)


def metrics_at(y: list[int], p: list[float], t: float) -> dict:
    tp = sum(1 for a, b in zip(y, p) if a and b >= t)
    fp = sum(1 for a, b in zip(y, p) if not a and b >= t)
    fn = sum(1 for a, b in zip(y, p) if a and b < t)
    tn = len(y) - tp - fp - fn
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"threshold": round(t, 4), "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4),
            "flagged_rate": round((tp + fp) / len(y), 4), "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn}}


def best_threshold(y: list[int], p: list[float]) -> float:
    cands = sorted({round(x, 4) for x in p})
    return max(cands, key=lambda t: (metrics_at(y, p, t)["f1"], -t))


def evaluate(name: str, y_val, p_val, y_te, p_te, extra: dict) -> dict:
    from sklearn.metrics import average_precision_score, roc_auc_score

    t = best_threshold(y_val, p_val)
    return {"model": name, **extra, "val_pr_auc": round(average_precision_score(y_val, p_val), 4),
            "test_pr_auc": round(average_precision_score(y_te, p_te), 4),
            "test_roc_auc": round(roc_auc_score(y_te, p_te), 4), "val_at_threshold": metrics_at(y_val, p_val, t),
            "test_at_threshold": metrics_at(y_te, p_te, t),
            "test_at_recall_0_8": metrics_at(y_te, p_te, recall_threshold(y_val, p_val, 0.8)),
            "test_at_top_decile": metrics_at(y_te, p_te, top_share_threshold(p_val, 0.10))}


def top_share_threshold(p, share: float) -> float:
    """Threshold that flags the top `share` of validation scores: the strict "high" operating point."""
    s = sorted(p, reverse=True)
    return round(s[max(0, int(len(s) * share) - 1)], 4)


def recall_threshold(y, p, target: float) -> float:
    """Highest threshold whose validation recall reaches the target (an alternative operating point)."""
    for t in sorted({round(x, 4) for x in p}, reverse=True):
        if metrics_at(y, p, t)["recall"] >= target:
            return t
    return 0.0


def main(a) -> int:
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score
    from sklearn.model_selection import train_test_split

    csv_path = Path(a.csv)
    if not csv_path.exists():
        sys.exit(f"{csv_path} not found: run `ONLY_FRAUD=1 scripts/download_data.sh` (Kaggle CC0 dataset).")
    rows, y = load(csv_path)
    X = np.array([encode(r) for r in rows])
    y = np.array(y)
    idx = np.arange(len(y))
    tr, rest = train_test_split(idx, test_size=0.4, stratify=y, random_state=a.seed)
    va, te = train_test_split(rest, test_size=0.5, stratify=y[rest], random_state=a.seed)
    print(f"{len(y)} rows, fraud rate {y.mean():.3f}; train {len(tr)}, val {len(va)}, test {len(te)}")

    t0 = time.perf_counter()
    best = None
    for c in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=c, class_weight="balanced", max_iter=2000).fit(X[tr], y[tr])
        ap = average_precision_score(y[va], m.predict_proba(X[va])[:, 1])
        if best is None or ap > best[0]:
            best = (ap, c, m)
    _, c_best, lr = best
    lr_res = evaluate("logistic_regression", y[va].tolist(), lr.predict_proba(X[va])[:, 1].tolist(), y[te].tolist(),
                      lr.predict_proba(X[te])[:, 1].tolist(), {"C": c_best,
                                                               "train_s": round(time.perf_counter() - t0, 2)})
    results = [lr_res]
    if not a.no_lgbm:
        try:
            import lightgbm as lgb

            t0 = time.perf_counter()
            g = lgb.LGBMClassifier(n_estimators=2000, learning_rate=0.03, num_leaves=15, min_child_samples=40,
                                   is_unbalance=True, random_state=a.seed, verbose=-1)
            g.fit(X[tr], y[tr], eval_set=[(X[va], y[va])], eval_metric="average_precision",
                  callbacks=[lgb.early_stopping(100, verbose=False)])
            results.append(evaluate("lightgbm", y[va].tolist(), g.predict_proba(X[va])[:, 1].tolist(),
                                    y[te].tolist(), g.predict_proba(X[te])[:, 1].tolist(),
                                    {"best_iteration": int(g.best_iteration_ or 0),
                                     "train_s": round(time.perf_counter() - t0, 2)}))
        except ImportError:
            print("lightgbm not installed: logistic regression only")
    winner = max(results, key=lambda r: r["val_pr_auc"])
    prevalence = float(y[te].mean())

    coefs = dict(zip(names(), [round(float(w), 6) for w in lr.coef_[0]]))
    model = {
        "model": "logistic_regression", "version": datetime.now(UTC).strftime("%Y-%m-%d"),
        "dataset": "Kaggle shivamb/vehicle-claim-fraud-detection (fraud_oracle.csv), licence CC0",
        "population": "US vehicle claims 1994-1996 (Oracle sample data), fraud rate "
                      f"{y.mean():.3f}; not VeriClaim's population",
        "features": FEATURES, "categorical": CATEGORICAL, "numeric": {k: list(v) for k, v in NUMERIC.items()},
        "intercept": round(float(lr.intercept_[0]), 6), "coefficients": coefs,
        "threshold": lr_res["test_at_threshold"]["threshold"],
        "threshold_rule": "max F1 on the validation split",
        "threshold_high": lr_res["test_at_top_decile"]["threshold"],
        "threshold_high_rule": "flags the top 10 % of validation scores (tabular_model_high)",
        "test_metrics": {k: lr_res[k] for k in ("test_pr_auc", "test_roc_auc", "test_at_threshold",
                                                "test_at_top_decile")},
        "test_prevalence": round(prevalence, 4),
        "trained_with": "eval/fraud_tabular.py",
    }
    MODEL_OUT.parent.mkdir(parents=True, exist_ok=True)
    MODEL_OUT.write_text(json.dumps(model, indent=2) + "\n")

    sec = {"meta": {"date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": len(y),
                    "fraud_rate": round(float(y.mean()), 4), "split": "stratified 60/20/20, seed " + str(a.seed),
                    "features": FEATURES, "excluded": "Fault, vehicle, driver, agent, police report, witness "
                                                      "(not collected by the VeriClaim claim form)"},
           "models": results, "winner_by_val_pr_auc": winner["model"], "shipped": "logistic_regression",
           "top_coefficients": sorted(coefs.items(), key=lambda kv: -abs(kv[1]))[:8]}
    sec["report_md"], sec["dashboard"] = render(sec, prevalence)
    out = Path(a.out)
    res = json.loads(out.read_text()) if out.exists() else {}
    keep = compare_dev() if a.compare_dev else (res.get("fraud_tabular") or {}).get("noisy_or_decision")
    if keep:
        sec["noisy_or_decision"] = keep
        sec["report_md"] += "\n\n" + keep["text"]
    res["fraud_tabular"] = sec
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n")
    if res.get("meta"):
        sys.path.insert(0, str(ROOT / "eval"))
        import report

        out.with_name("report.md").write_text(report.render(res))
    print(sec["report_md"])
    print(f"-> {MODEL_OUT.relative_to(ROOT)}")
    return 0


def compare_dev() -> dict:
    """Fraud-review F1 on the eval dev split with and without tabular_model_high in the noisy-OR. Mock mode: the
    fraud score and the tabular model are code over the same extracted evidence, so the stub does not bias it."""
    import os
    import subprocess
    import tempfile

    out = {}
    for flag in ("false", "true"):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "r.json"
            subprocess.run([sys.executable, str(ROOT / "eval" / "run_eval.py"), "--mode", "mock", "--split", "dev",
                            "--no-perturb", "--no-judge", "--out", str(f)], check=True, capture_output=True,
                           env={**os.environ, "FRAUD_TABULAR_IN_SCORE": flag})
            m = json.loads(f.read_text())["splits"]["dev"]
        fr = m["fraud"]["fraud_review"]
        out[flag] = {"precision": fr["precision"], "recall": fr["recall"], "f1": fr["f1"],
                     "risk_accuracy": m["fraud"]["risk_accuracy"], "route_accuracy": m["decision"]["route_accuracy"],
                     "n": m["n"]}
    off, on = out["false"], out["true"]
    used = (on["f1"] or 0) > (off["f1"] or 0)
    text = (f"**Noisy-OR decision** (eval dev split, {off['n']} cases, mock mode): fraud-review F1 "
            f"{off['f1']} without the tabular signal vs {on['f1']} with it (precision {off['precision']} vs "
            f"{on['precision']}, recall {off['recall']} vs {on['recall']}; route accuracy {off['route_accuracy']} vs "
            f"{on['route_accuracy']}). The tabular model is therefore "
            f"{'added to the score (FRAUD_TABULAR_IN_SCORE=true)' if used else 'kept as information only (FRAUD_TABULAR_IN_SCORE=false)'}.")
    return {"without": off, "with": on, "used_in_score": used, "text": text}


def pc(x) -> str:
    return f"{x * 100:.1f} %"


def render(sec: dict, prevalence: float) -> tuple[str, dict]:
    head = ["Model", "Val PR-AUC", "Test PR-AUC", "Test ROC-AUC", "Threshold (val max F1)", "Test precision",
            "Test recall", "Test F1", "Flagged", "Train time"]
    rows = [[r["model"], r["val_pr_auc"], r["test_pr_auc"], r["test_roc_auc"], r["test_at_threshold"]["threshold"],
             pc(r["test_at_threshold"]["precision"]), pc(r["test_at_threshold"]["recall"]),
             r["test_at_threshold"]["f1"], pc(r["test_at_threshold"]["flagged_rate"]), f"{r['train_s']} s"]
            for r in sec["models"]]
    lr = sec["models"][0]
    cm = lr["test_at_threshold"]["confusion"]
    r8 = lr["test_at_recall_0_8"]
    md = [(f"Kaggle vehicle-claim fraud data (CC0), {sec['meta']['rows']} claims, fraud rate "
          f"{pc(sec['meta']['fraud_rate'])}; {sec['meta']['split']}. Features: {', '.join(sec['meta']['features'])}. "
          f"Excluded: {sec['meta']['excluded']}.\n"),
          "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    md += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    md.append(f"\nShipped: logistic regression (plain coefficients in `backend/app/models/fraud_tabular.json`). "
              f"Best by validation PR-AUC: {sec['winner_by_val_pr_auc']}. A random ranking has PR-AUC = prevalence "
              f"({pc(prevalence)}).\n")
    md.append(f"Logistic regression on test at the validation threshold: tp {cm['tp']}, fp {cm['fp']}, fn {cm['fn']}, "
              f"tn {cm['tn']}. Operating point for 80 % validation recall: test precision "
              f"{pc(r8['precision'])}, recall {pc(r8['recall'])}, {pc(r8['flagged_rate'])} of claims flagged. "
              f"Strict \"high\" point (top 10 % of validation scores, used for `tabular_model_high`): test precision "
              f"{pc(lr['test_at_top_decile']['precision'])}, recall {pc(lr['test_at_top_decile']['recall'])}, "
              f"{pc(lr['test_at_top_decile']['flagged_rate'])} flagged (lift "
              f"{lr['test_at_top_decile']['precision'] / prevalence:.1f}x over the base rate).\n")
    md.append("Cost of errors: a false positive sends an honest claim to an adjuster (minutes of work, a delayed "
              "payment); a false negative pays a fraudulent claim. Because the model only routes to review and "
              "never denies, a lower threshold is acceptable if review capacity allows; accuracy alone is "
              f"meaningless here (flagging nothing is {pc(1 - prevalence)} accurate).\n")
    md.append("**Population mismatch**: US claims from 1994–1996 with different products, deductibles (USD) and "
              "claim channels. The model is shown as information on the agent page and is not used for decisions "
              "unless it improves fraud F1 on our dev split (see the decision below).")
    dash = {"note": ("Kaggle CC0 data (US, 1994–1996): another population than VeriClaim's. Only features our claims "
                     "provide; threshold chosen on validation, numbers on test."),
            "headline": [["Test PR-AUC (LR)", str(lr["test_pr_auc"])], ["Prevalence", pc(prevalence)],
                         ["Test precision", pc(lr["test_at_threshold"]["precision"])],
                         ["Test recall", pc(lr["test_at_threshold"]["recall"])]],
            "tables": [{"title": "Models (threshold = max F1 on validation)", "head": head, "rows": rows},
                       {"title": "Logistic regression, test confusion matrix", "head": ["", "flagged", "not flagged"],
                        "rows": [["fraud", cm["tp"], cm["fn"]], ["not fraud", cm["fp"], cm["tn"]]]},
                       {"title": "Largest coefficients (log-odds)", "head": ["Feature", "Coefficient"],
                        "rows": [[k, v] for k, v in sec["top_coefficients"]]}]}
    return "\n".join(md), dash


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(ROOT / "database" / "fraud" / "fraud_oracle.csv"))
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--no-lgbm", action="store_true")
    ap.add_argument("--compare-dev", action="store_true", help="measure the noisy-OR effect on the eval dev split")
    ap.add_argument("--out", default=str(ROOT / "eval" / "results.json"))
    sys.exit(main(ap.parse_args()))
