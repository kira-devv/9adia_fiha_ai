"""Letter language, LLM outages (llm_unavailable), scanned-PDF OCR path, RAG recall@k."""

from __future__ import annotations

import json
import re

import httpx

from app.infra.llm_gateway import Completion, MockLLM
from app.main import create_app
from tests.conftest import run_sample
from tests.test_uploads import FORM, SVG, pdf_bytes

ENGLISH_MARKERS = ("Dear", "covered", "Eligible amount", "The photos", "Collision damage", "deductible",
                   "Kind regards", "claims handler")


class DownLLM(MockLLM):
    """Primary and fallback both down for the given roles (LiteLLM raises after its fallbacks)."""

    def __init__(self, roles: set[str]):
        self.roles = roles

    async def complete(self, role, system, user, *, schema, images, pdf, mock_hint):
        if role in self.roles:
            raise RuntimeError("503 high demand (primary) / 503 (fallback)")
        return await super().complete(role, system, user, schema=schema, images=images, pdf=pdf, mock_hint=mock_hint)


class ScannedPdfLLM(MockLLM):
    """Answers the DocAgent's visual read of a scanned PDF; records that the PDF itself was sent."""

    def __init__(self):
        self.pdf_calls = 0

    async def complete(self, role, system, user, *, schema, images, pdf, mock_hint):
        if role == "doc" and pdf is not None:
            self.pdf_calls += 1
            return Completion(text=json.dumps({"is_repair_estimate": True, "amount_eur": 1850, "estimate_date":
                                               "2026-11-18", "reference": "SCAN-1", "zone": "front left door"}),
                              model="mock")
        return await super().complete(role, system, user, schema=schema, images=images, pdf=pdf, mock_hint=mock_hint)


async def _run(settings, strategy, sample: str):
    app = create_app(settings, strategy=strategy)
    async with app.router.lifespan_context(app):
        return await run_sample(app.state.svc, sample)


def _assert_french(letter_text: str, explanation: str) -> None:
    letter_text = re.sub(r"\[[^\]]*\]", "", letter_text)  # citation IDs (ev-policy-deductible, ...) are not prose
    assert "Madame, Monsieur" in letter_text and "Montant eligible : 1550 EUR." in letter_text
    assert "franchise 300 EUR" in explanation and "periode du contrat" in explanation
    for w in ENGLISH_MARKERS:
        assert w not in letter_text, f"English text in the French letter: {w!r}"


async def test_french_claim_gives_fully_french_letter_in_mock_mode(run_case):
    c = await run_case("CLM-DEMO-001")
    assert c.letter.language == "fr"
    _assert_french(c.letter.text, c.decision.explanation)
    assert c.decision.decision == "covered" and c.decision.route == "automatic"


async def test_french_letter_when_text_model_is_down(settings):
    c = await _run(settings, DownLLM({"text"}), "CLM-DEMO-001")
    assert c.decision.explanation_source == "template"
    _assert_french(c.letter.text, c.decision.explanation)


async def test_english_template_unchanged(run_case):
    c = await run_case("CLM-SYN-001")
    assert c.letter.language == "en"
    assert "Eligible amount = estimate 1850 EUR - deductible 300 EUR = 1550 EUR." in c.decision.explanation


async def test_vision_down_emits_llm_unavailable_and_routes_to_human(settings):
    c = await _run(settings, DownLLM({"vision"}), "CLM-SYN-001")
    codes = {(e.code, e.stage) for e in c.evidence_store.errors}
    assert ("llm_unavailable", "image") in codes
    assert not any(e.code == "extraction_failed" for e in c.evidence_store.errors)
    assert c.status == "extraction_failed"  # kit status; the error code says why
    assert c.decision.route == "human_review" and c.decision.needs_human_review
    assert c.pipeline_state == "done" and c.letter is not None


async def test_text_model_down_during_domain_check_emits_llm_unavailable(settings):
    app = create_app(settings, strategy=DownLLM({"text"}))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
            form = {**FORM, "incident_type": "other", "description": "Something happened yesterday afternoon."}
            r = await client.post("/api/claims", data=form, files=[("files", ("l.svg", SVG, "image/svg+xml"))])
            c = (await client.get(f"/api/claims/{r.json()['claim_id']}")).json()
    assert any(e["code"] == "llm_unavailable" and e["stage"] == "intake" for e in c["evidence_store"]["errors"])
    assert c["decision"]["route"] == "human_review"


async def test_scanned_pdf_goes_to_doc_model_ocr_path(settings):
    strategy = ScannedPdfLLM()
    app = create_app(settings, strategy=strategy)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
            files = [("files", ("l.svg", SVG, "image/svg+xml")), ("files", ("scan.pdf", pdf_bytes(), "application/pdf"))]
            r = await client.post("/api/claims", data=FORM, files=files)
            assert r.status_code == 202 and r.json()["files"][1]["status"] == "ok"
            c = (await client.get(f"/api/claims/{r.json()['claim_id']}")).json()
    assert strategy.pdf_calls == 1  # the PDF itself went to DOC_MODEL (no text layer)
    ev = {e["evidence_id"]: e for e in c["evidence_store"]["evidences"]}
    assert ev["ev-pdf-estimate-amount"]["attributes"] == {"amount_eur": 1850, "method": "llm-ocr"}
    assert c["decision"]["eligible_amount_eur"] == 1550


async def test_rag_recall_at_k_stored_per_claim_and_averaged(client):
    for sid in ("CLM-SYN-001", "CLM-SYN-004"):
        await client.post(f"/api/samples/{sid}/run")
    claims = (await client.get("/api/claims")).json()
    details = [(await client.get(f"/api/claims/{c['claim_id']}")).json() for c in claims]
    recalls = [d["metrics"]["rag_recall_at_k"] for d in details]
    assert all(r is not None and 0 <= r <= 1 for r in recalls) and all(d["metrics"]["rag_k"] == 3 for d in details)
    m = (await client.get("/api/metrics")).json()
    assert m["rag"]["claims"] == 2 and abs(m["rag"]["recall_at_k_mean"] - sum(recalls) / 2) < 1e-3


async def test_min_interval_paces_live_calls(tmp_path):
    import asyncio
    import time

    from app.infra.llm_gateway import Completion, LLMGateway
    from tests.conftest import make_settings

    class Instant:
        name = "live"

        async def complete(self, role, system, user, **kw):
            return Completion(text="ok", model="stub", tokens_in=1, tokens_out=1, cost_usd=0.0)

    s = make_settings(tmp_path).model_copy(update={"llm_min_interval_s": 0.2, "llm_concurrency": 3})
    llm = LLMGateway(s, strategy=Instant())
    t0 = time.monotonic()
    await asyncio.gather(*(llm.text("letter", "s", f"u{i}") for i in range(3)))
    assert time.monotonic() - t0 >= 0.4  # 3 starts, 0.2 s apart
    t0 = time.monotonic()
    await llm.text("letter", "s", "u0")  # cached: no wait
    assert time.monotonic() - t0 < 0.1
