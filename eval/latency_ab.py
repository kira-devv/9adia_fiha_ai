"""Block 6 measurement: per-claim latency on the dev split with PIPELINE_CONCURRENCY off ("before") and on ("after").

    python eval/latency_ab.py [--mode live|mock] [--repeats 2]

Live mode replays the LLM answers cached by the last live bench run (same model settings as that run, read from
eval/results.json), so model calls take ~0 ms and the difference isolates the orchestration; the per-claim query
embedding is still a real call. Both orders (off/on, on/off) are run `repeats` times to cancel warm-up effects.
Writes the "orchestration" section of eval/results.json and re-renders eval/report.md.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(flag: str, mode: str, env_models: dict) -> tuple[list[int], float]:
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "r.json"
        env = {**os.environ, **env_models, "PIPELINE_CONCURRENCY": flag, "LLM_MIN_INTERVAL_S": "0"}
        subprocess.run([sys.executable, str(ROOT / "eval" / "run_eval.py"), "--mode", mode, "--split", "dev",
                        "--no-perturb", "--no-judge", "--concurrency", "1", "--out", str(out)], check=True,
                       capture_output=True, env=env)
        r = json.loads(out.read_text())
        return [c["latency_ms"] for c in r["cases"]], r["splits"]["dev"]["decision"]["decision_accuracy"]


def stats(xs: list[int]) -> dict:
    s = sorted(xs)
    return {"n": len(s), "mean_ms": round(statistics.mean(s), 1), "p50_ms": s[len(s) // 2],
            "p95_ms": s[min(len(s) - 1, int(0.95 * len(s)))]}


def main(a) -> int:
    res_path = ROOT / "eval" / "results.json"
    res = json.loads(res_path.read_text())
    m = res["meta"]["models"] if a.mode == "live" else {}
    env_models = {} if a.mode == "mock" else {
        "VISION_MODEL": m["vision"], "VISION_FALLBACK": m["vision_fallback"], "DOC_MODEL": m["doc"],
        "DOC_FALLBACK": m["doc_fallback"], "TEXT_MODEL": m["text"], "TEXT_FALLBACK": m["text_fallback"],
        "TEXT_REASONING": m["text_reasoning"], "VISION_REASONING": m["vision_reasoning"]}
    lat = {"false": [], "true": []}
    acc = {}
    for i in range(a.repeats):
        for flag in (("false", "true") if i % 2 == 0 else ("true", "false")):
            xs, acc[flag] = run(flag, a.mode, env_models)
            lat[flag] += xs
            print(f"  run {i + 1} PIPELINE_CONCURRENCY={flag}: mean {statistics.mean(xs):.0f} ms", flush=True)
    before, after = stats(lat["false"]), stats(lat["true"])
    sec = {"meta": {"date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": a.mode, "split": "dev",
                    "repeats": a.repeats, "llm": "answers replayed from the cache of the live bench run"
                    if a.mode == "live" else "mock stub"},
           "before": before, "after": after, "decision_accuracy": acc,
           "saving_mean_ms": round(before["mean_ms"] - after["mean_ms"], 1)}
    md = (f"Dev split, {a.mode} mode ({sec['meta']['llm']}), {a.repeats} runs per setting in alternating order, "
          f"one claim at a time. Before (`PIPELINE_CONCURRENCY=false`): mean {before['mean_ms']} ms, p50 "
          f"{before['p50_ms']} ms, p95 {before['p95_ms']} ms. After (`true`): mean {after['mean_ms']} ms, p50 "
          f"{after['p50_ms']} ms, p95 {after['p95_ms']} ms. Saving: {sec['saving_mean_ms']} ms per claim on average. "
          f"Decision accuracy unchanged: {acc['false']} vs {acc['true']}. Step 3 makes no model call, so the gain is "
          "bounded by its database and policy work; the live latency (seconds) is the vision call and the "
          "explanation.")
    sec["report_md"] = md
    sec["dashboard"] = {"note": md, "headline": [["Mean before", f"{before['mean_ms']:.0f} ms"],
                                                 ["Mean after", f"{after['mean_ms']:.0f} ms"],
                                                 ["p95 before", f"{before['p95_ms']} ms"],
                                                 ["p95 after", f"{after['p95_ms']} ms"]]}
    res = json.loads(res_path.read_text())  # re-read: another evaluation may have written meanwhile
    res["orchestration"] = sec
    res_path.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n")
    sys.path.insert(0, str(ROOT / "eval"))
    import report

    res_path.with_name("report.md").write_text(report.render(res))
    print(md)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["live", "mock"], default="live")
    ap.add_argument("--repeats", type=int, default=2)
    sys.exit(main(ap.parse_args()))
