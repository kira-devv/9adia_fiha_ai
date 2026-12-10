"""The 4 official synthetic cases (expected-results.json) + the kit demo claim, in mock mode."""

from __future__ import annotations

import json

import jsonschema
import pytest

from tests.conftest import DATA

EXPECTED = {e["claim_id"]: e for e in json.loads((DATA / "synthetic-dataset/expected-results.json").read_text())}
SCHEMA = json.loads((DATA / "contracts/evidence-store.schema.json").read_text())


@pytest.mark.parametrize("sample_id", sorted(EXPECTED))
async def test_official_case(run_case, sample_id):
    c = await run_case(sample_id)
    e = EXPECTED[sample_id]
    d = c.decision
    assert c.pipeline_state == "done"
    assert d.decision == e["coverage_decision"], d.reasons
    assert d.route == e["route"]
    assert c.evidence_store.fraud.risk_level == e["fraud_risk"]
    assert set(e["required_citations"]) <= set(d.citations), d.citations
    # every cited id exists in its own ID space
    assert {x for x in d.citations if x.startswith("ev-")} <= c.evidence_store.ids()
    assert {x for x in d.citations if x.startswith("C-")} <= {"C-01", "C-02", "C-03", "C-04", "C-05"}
    assert c.evidence_store.status != "citation_invalid"
    assert c.letter and "fraud" not in c.letter.text.lower()
    assert all(s.state == "done" for s in c.steps)


async def test_syn001_amount_and_confidence(run_case):
    c = await run_case("CLM-SYN-001")
    assert c.decision.eligible_amount_eur == 1550
    assert c.decision.confidence >= 0.7
    assert c.evidence_store.fraud.score == pytest.approx(0.12)
    assert c.evidence_store.consistency.status == "consistent"


async def test_syn002_missing_evidence_is_not_fraud(run_case):
    c = await run_case("CLM-SYN-002")
    assert c.evidence_store.fraud.risk_level == "unknown"
    assert c.evidence_store.fraud.signals == []
    assert c.decision.eligible_amount_eur is None
    assert any("estimate" in e.message for e in c.evidence_store.errors)


async def test_syn003_exact_score_and_signals(run_case):
    c = await run_case("CLM-SYN-003")
    f = c.evidence_store.fraud
    assert f.score == pytest.approx(0.7712, abs=1e-3)
    assert set(f.signals) == {"estimate_before_incident", "amount_mismatch", "severity_amount_mismatch"}
    for s in f.signal_details:
        assert set(s.evidence_ids) <= c.evidence_store.ids()
    assert c.evidence_store.consistency.status == "inconsistent"


async def test_syn004_gate_keeps_anomalies_visible(run_case):
    c = await run_case("CLM-SYN-004")
    assert c.evidence_store.fraud.risk_level == "low"
    assert c.evidence_store.consistency.issues  # estimate before incident, body-work estimate, amount
    assert c.decision.eligible_amount_eur == 0


async def test_demo_claim_inline_policy(run_case):
    c = await run_case("CLM-DEMO-001")
    assert c.decision.decision == "covered" and c.decision.route == "automatic"
    assert c.decision.eligible_amount_eur == 1550
    assert c.letter.language == "fr"
    assert any("POL-SYN-001" in n for n in c.normalization_notes)
    assert sum(e.source_type == "image" for e in c.evidence_store.evidences) == 3  # incl. "no damage" photos


@pytest.mark.parametrize("sample_id", sorted(EXPECTED) + ["CLM-DEMO-001"])
async def test_evidence_store_matches_kit_schema(run_case, sample_id):
    c = await run_case(sample_id)
    doc = c.evidence_store.model_dump(mode="json")
    # the kit schema does not know our "history" source type (none in these cases) -> strict validation
    jsonschema.validate(doc, SCHEMA)


EXTENDED = json.loads((DATA / "contracts/evidence-store.extended.schema.json").read_text())


@pytest.mark.parametrize("sample_id", sorted(EXPECTED) + ["CLM-DEMO-001"])
async def test_evidence_store_matches_extended_schema(run_case, sample_id):
    c = await run_case(sample_id)
    jsonschema.validate(c.evidence_store.model_dump(mode="json"), EXTENDED)


async def test_history_evidence_needs_the_extended_schema(client):
    from tests.test_uploads import EST, SVG, post

    await post(client, [("l.svg", SVG, "image/svg+xml"), ("est.txt", EST, "text/plain")])
    r = await post(client, [("l.svg", SVG, "image/svg+xml"), ("est.txt", EST, "text/plain")])
    store = (await client.get(f"/api/claims/{r.json()['claim_id']}")).json()["evidence_store"]
    assert any(e["source_type"] == "history" for e in store["evidences"])
    jsonschema.validate(store, EXTENDED)  # documented extension: passes
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(store, SCHEMA)  # the kit schema does not know "history"
