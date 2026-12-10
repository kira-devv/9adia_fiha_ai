"""Tabular fraud model: features from the store only, information by default, opt-in signal cites its evidence."""

from __future__ import annotations

import json

import jsonschema
import pytest

from app.reasoning import fraud, tabular
from app.reasoning.validator import validate_decision
from tests.conftest import DATA, make_settings, run_sample

KIT = json.loads((DATA / "contracts/evidence-store.schema.json").read_text())
EXTENDED = json.loads((DATA / "contracts/evidence-store.extended.schema.json").read_text())


def test_model_file_has_metadata_and_plain_coefficients():
    m = tabular.load_model()
    assert m["model"] == "logistic_regression" and "CC0" in m["dataset"]
    assert 0 < m["threshold"] < m["threshold_high"] < 1
    assert set(m["features"]) == set(m["categorical"]) | set(m["numeric"])
    assert all(isinstance(v, float) for v in m["coefficients"].values())


def test_bins_match_the_training_data():
    assert [tabular._days_bin(d) for d in (0, 3, 10, 20, 400)] == ["none", "1 to 7", "8 to 15", "15 to 30",
                                                                  "more than 30"]
    assert [tabular._claims_bin(n) for n in (0, 1, 3, 9)] == ["none", "1", "2 to 4", "more than 4"]
    assert tabular._base_policy(["collision_damage"]) == "Collision"
    assert tabular._base_policy(["collision_damage", "theft"]) == "All Perils"
    assert tabular._base_policy(["theft"]) == "Liability"


async def test_information_only_by_default(run_case):
    c = await run_case("CLM-SYN-001")
    t = c.evidence_store.fraud.tabular
    assert t and 0 <= t["score"] <= 1 and t["features"]["BasePolicy"] in ("Collision", "All Perils", "Liability")
    assert "tabular_model_high" not in c.evidence_store.fraud.signals
    assert c.evidence_store.get("ev-risk-tabular") is None
    jsonschema.validate(c.evidence_store.model_dump(mode="json"), KIT)  # still kit-compatible


async def test_opt_in_signal_cites_model_evidence(tmp_path, monkeypatch):
    from app.main import create_app

    real = tabular.assess

    def always_high(store, claim_date):
        info = real(store, claim_date)
        return info | {"high": True} if info else info

    monkeypatch.setattr(tabular, "assess", always_high)
    app = create_app(make_settings(tmp_path, fraud_tabular_in_score=True))
    async with app.router.lifespan_context(app):
        svc = app.state.svc
        c = await run_sample(svc, "CLM-SYN-001")
        store = c.evidence_store
        assert "tabular_model_high" in store.fraud.signals
        ev = store.get("ev-risk-tabular")
        assert ev.source_type == "model" and ev.attributes["used"] is True
        sig = next(s for s in store.fraud.signal_details if s.signal_id == "tabular_model_high")
        assert sig.evidence_ids == ["ev-risk-tabular"]
        assert store.fraud.score == fraud.noisy_or([0.20])  # SYN-001 has no other signal
        jsonschema.validate(store.model_dump(mode="json"), EXTENDED)
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(store.model_dump(mode="json"), KIT)  # documented extension
        assert validate_decision(c.decision, store, svc.contract.ids) == []
