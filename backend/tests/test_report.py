"""Client explanation ("How we decided") and GET /api/claims/{id}/report.pdf."""

from __future__ import annotations

import io

import pytest

from app.report import amount_lines, decision_rows, main_reason, outcome_of
from app.routers.samples import start_sample

CLIENT_FORBIDDEN = ("fraud", "risk", "needs_human_review", "invalid_input", "fraud_review")


def _client_text(c) -> str:
    return " ".join([main_reason(c)] + [f"{r.question} {r.answer} {r.source}" for r in decision_rows(c)]).lower()


@pytest.mark.parametrize("sample_id, outcome, marks", [
    ("CLM-SYN-001", "covered", ["yes", "yes", "yes", "yes", "final"]),
    ("CLM-SYN-002", "review", ["yes", "yes", "warn", "final"]),        # no estimate: stops at the documents
    ("CLM-SYN-003", "review", ["yes", "yes", "yes", "warn", "final"]),  # contradictions: stops at the cross-check
    ("CLM-SYN-004", "not_covered", ["yes", "no", "final"]),             # exclusion: stops at the policy
])
async def test_rows_stop_at_the_deciding_check(run_case, sample_id, outcome, marks):
    c = await run_case(sample_id)
    assert outcome_of(c) == outcome
    rows = decision_rows(c)
    assert [r.mark for r in rows] == marks
    assert rows[-1].question == "Result"
    for r in rows[:-1]:
        assert r.source and r.open_ids, r  # every check has a source chip that opens something
    assert not any(w in _client_text(c) for w in CLIENT_FORBIDDEN)


async def test_amount_explained_uses_the_decision_values(run_case):
    c = await run_case("CLM-SYN-001")
    headline, lines = amount_lines(c)
    assert lines == [("Repair estimate", 1850.0), ("Deductible", -300.0), ("Your payout", 1550.0)]
    assert float(headline) == c.decision.eligible_amount_eur == 1550.0
    assert amount_lines(await run_case("CLM-SYN-004")) == ("0", [])
    assert amount_lines(await run_case("CLM-SYN-003")) == ("Not decided yet", [])


async def test_report_pdf(client, svc):
    r = await client.post("/api/samples/CLM-SYN-001/run")
    cid = r.json()["claim_id"]
    pdf = await client.get(f"/api/claims/{cid}/report.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf"
    assert f'filename="{cid}-report.pdf"' in pdf.headers["content-disposition"]

    from pypdf import PdfReader  # reportlab output, read back to check the sections are there

    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    for needed in (cid, "Your claim is covered", "How we decided", "Your payout", "What we looked at", "C-05"):
        assert needed in text, needed
    assert "fraud" not in text.lower()


async def test_report_pdf_not_ready_and_not_found(client, svc):
    queued = await start_sample(svc, "CLM-SYN-001")  # created, pipeline not run
    r = await client.get(f"/api/claims/{queued.claim_id}/report.pdf")
    assert r.status_code == 409 and r.json()["code"] == "not_ready"
    assert (await client.get("/api/claims/VC-00000000-NOPE00/report.pdf")).status_code == 404
    assert (await client.get("/api/claims/bad..id/report.pdf")).status_code == 404
