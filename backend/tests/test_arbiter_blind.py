"""The arbiter is blind: structurally (AST) and behaviourally (runs with raw files gone)."""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

import pytest

from app.reasoning import arbiter

FORBIDDEN_MODULES = {"agents", "infra", "os", "pathlib", "io", "shutil", "builtins", "importlib", "subprocess"}
FORBIDDEN_CALLS = {"open", "__import__", "exec", "eval", "compile"}


def test_arbiter_imports_nothing_that_can_reach_raw_files():
    tree = ast.parse(Path(arbiter.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                assert a.name.split(".")[0] not in FORBIDDEN_MODULES, a.name
        elif isinstance(node, ast.ImportFrom):
            parts = set((node.module or "").split("."))
            assert not (parts & FORBIDDEN_MODULES), node.module
            for a in node.names:
                assert a.name not in FORBIDDEN_MODULES, a.name
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in FORBIDDEN_CALLS, node.func.id
        elif isinstance(node, ast.Attribute):
            assert node.attr not in {"read_text", "read_bytes", "open"}, node.attr


@pytest.mark.parametrize("sample_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
async def test_arbiter_runs_with_raw_files_absent(run_case, svc, sample_id):
    c = await run_case(sample_id)
    shutil.rmtree(svc.storage.root)  # every uploaded/converted file is gone
    assert not svc.storage.root.exists()
    again = arbiter.decide(c.evidence_store, c.clauses, min_confidence_auto=svc.settings.min_confidence_auto)
    assert (again.decision, again.route, again.citations) == (c.decision.decision, c.decision.route,
                                                               c.decision.citations)
    assert again.eligible_amount_eur == c.decision.eligible_amount_eur


def test_arbiter_signature_takes_only_store_and_clauses():
    import inspect

    params = list(inspect.signature(arbiter.decide).parameters)
    assert params == ["store", "clauses", "min_confidence_auto"]
