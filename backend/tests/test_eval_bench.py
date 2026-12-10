"""Evaluation bench guards: no circular labels, frozen test split, deterministic generator, runnable bench."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "eval"
sys.path.insert(0, str(EVAL))

import gen_cases  # noqa: E402
import metrics  # noqa: E402

LABELLING = ["gen_cases.py", "perturb.py", "metrics.py", "judge.py"]


@pytest.mark.parametrize("name", LABELLING)
def test_labelling_code_never_imports_the_backend(name):
    tree = ast.parse((EVAL / name).read_text())
    for node in ast.walk(tree):
        mods = []
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
        for m in mods:
            assert m.split(".")[0] not in {"app", "backend"}, f"{name} imports {m}"
    # no path to the backend either (e.g. sys.path.insert(0, ROOT / "backend")); docstrings may mention it
    docs = {id(b.body[0].value) for b in ast.walk(tree) if isinstance(b, (ast.Module, ast.FunctionDef, ast.ClassDef))
            and b.body and isinstance(b.body[0], ast.Expr) and isinstance(b.body[0].value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            assert "backend" not in node.value, f"{name}: {node.value[:60]!r}"


def test_every_template_has_a_complete_hand_written_answer():
    clauses = {"C-01", "C-02", "C-03", "C-04", "C-05"}
    for t in gen_cases.TEMPLATES:
        e = t.expected
        assert e["decision"] in {"covered", "not_covered", "undetermined"}, t.name
        assert e["route"] in {"automatic", "human_review", "fraud_review"}, t.name
        assert e["risk"] in {"low", "medium", "high", "unknown"}, t.name
        assert e["required_clauses"] and set(e["required_clauses"]) <= clauses, t.name
        assert t.should_route_human == (e["route"] != "automatic"), t.name


def test_generator_is_deterministic_and_split_hash_detects_changes(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    la = gen_cases.generate(30, 5, a, tmp_path / "la.jsonl")
    gen_cases.generate(30, 5, b, tmp_path / "lb.jsonl")
    ha, hb = gen_cases.split_hash(a, tmp_path / "la.jsonl"), gen_cases.split_hash(b, tmp_path / "lb.jsonl")
    assert ha == hb
    assert {x["split"] for x in la} == {"dev", "test"}
    assert abs(sum(x["split"] == "test" for x in la) - 12) <= 1
    victim = next(x["case_id"] for x in la if x["split"] == "test")
    f = next(p for p in (a / victim).iterdir() if p.suffix in (".txt", ".svg"))
    f.write_text(f.read_text() + " ")
    assert gen_cases.split_hash(a, tmp_path / "la.jsonl") != ha


def test_runner_refuses_a_changed_test_split(tmp_path):
    import run_eval

    cases, labels = tmp_path / "c", tmp_path / "l.jsonl"
    gen_cases.generate(20, 3, cases, labels)
    hash_file = tmp_path / "h.sha256"
    hash_file.write_text(gen_cases.split_hash(cases, labels) + "\n")
    assert run_eval.check_hash(cases, hash_file, labels)
    victim = next(json.loads(x)["case_id"] for x in labels.read_text().splitlines() if '"split": "test"' in x)
    (cases / victim / "claim.json").write_text("{}")
    with pytest.raises(SystemExit, match="REFUSED"):
        run_eval.check_hash(cases, hash_file, labels)


@pytest.mark.parametrize("vehide", [True, False])
def test_committed_hash_matches_the_committed_seed(tmp_path, monkeypatch, vehide):
    """The frozen test split must be rebuilt identically on a fresh clone without the VehiDE dataset."""
    if not vehide:
        monkeypatch.setattr(gen_cases, "VEHIDE", tmp_path / "no-vehide")
    want, seed_n = (EVAL / "test_split.sha256").read_text().split(None, 1)
    params = dict(x.split("=") for x in seed_n.split())
    labels = tmp_path / "labels.jsonl"
    gen_cases.generate(int(params["n"]), int(params["seed"]), tmp_path / "cases", labels)
    assert gen_cases.split_hash(tmp_path / "cases", labels) == want


def test_metrics_basics():
    assert metrics.prf(8, 2, 2)["f1"] == 0.8
    lo, hi = metrics.wilson(15, 20)
    assert lo < 0.75 < hi
    assert metrics.pct([1, 2, 3, 4, 100], 95) == 100


def test_bench_runs_end_to_end_in_mock_mode(tmp_path):
    cases, labels, out = tmp_path / "cases", tmp_path / "labels.jsonl", tmp_path / "results.json"
    gen_cases.generate(16, 9, cases, labels)
    r = subprocess.run([sys.executable, str(EVAL / "run_eval.py"), "--mode", "mock", "--split", "dev", "--no-judge",
                        "--cases", str(cases), "--labels", str(labels), "--out", str(out)],
                       capture_output=True, text=True, timeout=300, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-2000:]
    res = json.loads(out.read_text())
    assert res["meta"]["mode"] == "mock" and res["headline"]["n"] > 0
    assert res["headline"]["invalid_citation_rate"] == 0
    assert (tmp_path / "report.md").read_text().startswith("# VeriClaim evaluation report")
    assert res["perturbations"]["n"] > 0 and res["perturbations"]["usable_state_rate"] == 1.0


def test_hard_fraud_cases_expected_scores_follow_the_rules(tmp_path):
    """eval/fraud_hard.py: hand-written expected scores = noisy-OR of the written weights, and the expected routes sit
    on the right side of the thresholds; the main generator's frozen split is untouched (amount draws unchanged)."""
    import fraud_hard

    from app.config import get_settings
    from app.reasoning.fraud import WEIGHTS, noisy_or

    s = get_settings()
    for t, score, _why in fraud_hard.HARD:
        assert noisy_or([WEIGHTS[x] for x in t.signals]) == pytest.approx(score, abs=1e-3), t.name
        level = "low" if score < s.fraud_medium_threshold else "medium" if score <= s.fraud_high_threshold else "high"
        assert level == t.expected["risk"], t.name
        assert (t.expected["route"] == "fraud_review") == (level == "high"), t.name
