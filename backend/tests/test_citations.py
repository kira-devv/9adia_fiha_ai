"""Citation validator (3 levels) and the reject -> regenerate once -> citation_invalid flow."""

from __future__ import annotations

import pytest

from app.domain import Decision, Reason, ReasonValue
from app.infra.llm_gateway import Completion, MockLLM
from app.main import create_app
from app.reasoning import arbiter as arbiter_mod
from app.reasoning.validator import validate_decision, validate_text
from tests.conftest import run_sample

CONTRACT = {"C-01", "C-02", "C-03", "C-04", "C-05"}


class ScriptedLLM(MockLLM):
    """Mock whose explanation answers are scripted (the 'LLM' is the one under test)."""

    def __init__(self, answers: list[str]):
        self.answers = list(answers)
        self.prompts: list[str] = []

    async def complete(self, role, system, user, *, schema, images, pdf, mock_hint):
        if role == "text" and "ALLOWED_IDS" in user:
            self.prompts.append(user)
            return Completion(text=self.answers.pop(0) if self.answers else "", model="mock")
        return await super().complete(role, system, user, schema=schema, images=images, pdf=pdf,
                                      mock_hint=mock_hint)


async def _run_with(settings, strategy, sample="CLM-SYN-001"):
    app = create_app(settings, strategy=strategy)
    async with app.router.lifespan_context(app):
        return await run_sample(app.state.svc, sample)


GOOD = ("Your collision claim is covered [ev-form-incident-type, ev-policy-validity, C-01]. The estimate is "
        "1850 EUR [ev-pdf-estimate-amount] and the deductible of 300 EUR is applied [ev-policy-deductible, C-05], "
        "so the eligible amount is 1550 EUR.")
INVENTED = "Your claim is covered as shown by the police report [ev-police-report] and clause [C-09]."


async def test_valid_llm_explanation_is_kept(settings):
    c = await _run_with(settings, ScriptedLLM([GOOD]))
    assert c.decision.explanation == GOOD
    assert c.decision.explanation_source == "llm"
    assert c.decision.regenerations == 0
    assert c.evidence_store.rejections == []


async def test_invented_citation_rejected_then_regenerated_once(settings):
    llm = ScriptedLLM([INVENTED, GOOD])
    c = await _run_with(settings, llm)
    assert c.decision.explanation == GOOD and c.decision.explanation_source == "llm"
    assert c.decision.regenerations == 1 and c.metrics.regenerations == 1
    rej = c.evidence_store.rejections
    assert len(rej) == 1 and rej[0].output == INVENTED
    assert any("ev-police-report" in e for e in rej[0].errors) and any("C-09" in e for e in rej[0].errors)
    # the regeneration prompt carried the error list
    assert "REJECTED" in llm.prompts[1] and "ev-police-report" in llm.prompts[1]
    assert c.decision.route == "automatic" and c.status == "ok"


async def test_second_failure_gives_citation_invalid_and_human_review(settings):
    c = await _run_with(settings, ScriptedLLM([INVENTED, INVENTED]))
    assert c.status == "citation_invalid"
    assert c.decision.route == "human_review" and c.decision.needs_human_review
    assert c.decision.explanation_source == "template"
    assert "ev-police-report" not in c.decision.explanation
    assert len(c.evidence_store.rejections) == 2  # both bad outputs stay visible
    assert any(e.code == "citation_invalid" for e in c.evidence_store.errors)


async def test_llm_amount_hallucination_is_rejected(settings):
    bad = "Your claim is covered [ev-pdf-estimate-amount, C-01] and you will receive 9800 EUR [C-05]."
    c = await _run_with(settings, ScriptedLLM([bad, GOOD]))
    assert c.decision.regenerations == 1
    assert any("9800" in e for e in c.evidence_store.rejections[0].errors)


async def test_accusatory_wording_is_rejected(settings):
    bad = "This looks like fraud [ev-pdf-estimate-amount, C-04]."
    c = await _run_with(settings, ScriptedLLM([bad, bad]), "CLM-SYN-003")
    assert c.status == "citation_invalid"
    assert "fraud" not in c.decision.explanation.lower()


async def test_llm_down_falls_back_to_template(settings):
    class Down(MockLLM):
        async def complete(self, role, *a, **k):
            if role == "text":
                raise RuntimeError("rate limited on both providers")
            return await super().complete(role, *a, **k)

    c = await _run_with(settings, Down())
    assert c.pipeline_state == "done" and c.decision.explanation_source == "template"
    assert c.decision.decision == "covered"


# ------------------------------------------------------------------ validator unit tests
async def test_level1_unknown_ids(run_case):
    c = await run_case("CLM-SYN-001")
    d = c.decision.model_copy(deep=True)
    d.reasons[0].citations += ["ev-made-up", "C-77"]
    errs = validate_decision(d, c.evidence_store, CONTRACT)
    assert any("ev-made-up" in e for e in errs) and any("C-77" in e for e in errs)


async def test_level2_reason_without_citation_and_no_clause(run_case):
    c = await run_case("CLM-SYN-001")
    d = Decision(decision="covered", route="automatic", confidence=0.9,
                 reasons=[Reason(code="coverage_active", text="covered", citations=[])])
    errs = validate_decision(d, c.evidence_store, CONTRACT)
    assert any("no citation" in e for e in errs) and any("no contract clause" in e for e in errs)


async def test_level3_value_must_match_cited_evidence(run_case):
    c = await run_case("CLM-SYN-001")
    d = Decision(decision="covered", route="automatic", confidence=0.9, citations=["ev-pdf-estimate-amount", "C-05"],
                 reasons=[Reason(code="deductible_applied", text="Estimate is 9800 EUR",
                                 citations=["ev-pdf-estimate-amount", "C-05"],
                                 values=[ReasonValue(field="amount_eur", value=9800,
                                                     evidence_id="ev-pdf-estimate-amount")])])
    errs = validate_decision(d, c.evidence_store, CONTRACT)
    assert errs and "9800" in errs[0] and "1850" in errs[0]


async def test_level3_clause_must_match_reason_rule(run_case):
    c = await run_case("CLM-SYN-001")
    d = Decision(decision="covered", route="automatic", confidence=0.9,
                 reasons=[Reason(code="deductible_applied", text="x", citations=["ev-policy-deductible", "C-02"])])
    assert any("needs one of ['C-05']" in e for e in validate_decision(d, c.evidence_store, CONTRACT))


async def test_text_validator_flags_unknown_and_uncited_ids(run_case):
    c = await run_case("CLM-SYN-001")
    errs = validate_text("Covered [ev-pdf-estimate-amount, ev-nope, C-03].", c.decision, c.evidence_store)
    assert any("ev-nope" in e and "not in the EvidenceStore" in e for e in errs)
    assert any("C-03" in e for e in errs)


async def test_arbiter_output_with_invented_citation_is_rejected_and_routed(settings, monkeypatch):
    real = arbiter_mod.decide

    def bad_decide(store, clauses, *, min_confidence_auto=0.7):
        d = real(store, clauses, min_confidence_auto=min_confidence_auto)
        d.reasons[0].citations.append("ev-invented-proof")
        d.citations.append("ev-invented-proof")
        return d

    monkeypatch.setattr(arbiter_mod, "decide", bad_decide)
    c = await _run_with(settings, None)
    assert c.status == "citation_invalid" and c.decision.route == "human_review"
    assert c.decision.decision == "undetermined"
    assert c.evidence_store.rejections[0].stage == "arbiter"
    assert "ev-invented-proof" in str(c.evidence_store.rejections[0].output)


@pytest.mark.parametrize("sample_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
async def test_every_official_decision_validates_cleanly(run_case, svc, sample_id):
    c = await run_case(sample_id)
    assert validate_decision(c.decision, c.evidence_store, svc.contract.ids) == []


async def test_every_reason_must_cite_its_clause(run_case):
    c = await run_case("CLM-SYN-001")
    d = c.decision.model_copy(deep=True)
    r = next(x for x in d.reasons if x.code == "deductible_applied")
    r.citations = [x for x in r.citations if x != "C-05"]
    d.citations = [x for x in d.citations if x != "C-05"]
    errs = validate_decision(d, c.evidence_store, CONTRACT)
    assert any("deductible_applied cites no contract clause" in e for e in errs)


async def test_history_claim_still_cites_deductible_clause(client):
    from tests.test_uploads import EST, SVG, post

    await post(client, [("l.svg", SVG, "image/svg+xml"), ("est.txt", EST, "text/plain")])
    r = await post(client, [("l.svg", SVG, "image/svg+xml"), ("est.txt", EST, "text/plain")])
    c = (await client.get(f"/api/claims/{r.json()['claim_id']}")).json()
    assert "prior_claims_same_policy" in c["evidence_store"]["fraud"]["signals"]
    assert c["decision"]["decision"] == "covered" and c["decision"]["route"] == "automatic"
    assert {"C-01", "C-05"} <= set(c["decision"]["citations"]) and c["status"] == "ok"
