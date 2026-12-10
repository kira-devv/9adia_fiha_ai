"""Client-facing explanation of a finished claim: the "How we decided" rows and the full report PDF.

Presentation only: it reads a finished ClaimDetail (arbiter reasons, consistency status, evidence, clauses) and never
changes a decision. The same rules are mirrored for the web page in frontend/src/lib/decided.ts: keep both in step.
Client wording: no fraud vocabulary, no raw status codes.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from .domain import ClaimDetail

Mark = Literal["yes", "no", "warn", "final"]
Outcome = Literal["covered", "not_covered", "review"]

INCIDENT = {"collision": "Car accident (collision)", "mechanical_failure": "Mechanical failure", "theft": "Theft",
            "glass": "Broken glass", "other": "Other"}
SOURCE = {"form": "Claim form", "image": "Photo", "pdf": "Repair estimate", "audio": "Audio", "contract": "Policy"}
CLIENT_SOURCES = set(SOURCE)  # history and model evidence are for the claims handler, not the client
NO_CODES = {"exclusion_mechanical": "No, mechanical failure without a collision is excluded.",
            "coverage_missing": "No, your policy does not include collision damage cover.",
            "outside_policy_period": "No, the incident date is outside your policy period."}
WARN_POLICY = {"policy_missing": "We could not find your policy.",
               "no_clause_for_type": "Your policy has no rule for this type of incident."}


@dataclass
class Row:
    key: str
    question: str
    mark: Mark
    answer: str
    source: str = ""
    open_ids: list[str] = field(default_factory=list)


def outcome_of(c: ClaimDetail) -> Outcome | None:
    """Same as outcomeOf() in frontend/src/lib/format.ts: the route wins over the decision."""
    d = c.decision
    if c.pipeline_state != "done" or d is None:
        return None
    if d.route != "automatic":
        return "review"
    return "covered" if d.decision == "covered" else "not_covered" if d.decision == "not_covered" else "review"


def decision_rows(c: ClaimDetail) -> list[Row]:
    """The checks a client reads top to bottom; the list stops at the row that decided the outcome."""
    d, out = c.decision, outcome_of(c)
    if d is None or out is None:
        return []
    by = {r.code: r for r in d.reasons}
    cites = lambda code: list(by[code].citations) if code in by else []  # noqa: E731
    rows: list[Row] = []

    def final() -> list[Row]:
        text = {"covered": "Your claim is covered.", "not_covered": "Your claim is not covered.",
                "review": "Our team will review your claim."}[out]
        return rows + [Row("result", "Result", "final", text)]

    # 1. a car claim?
    form = ["ev-form-incident-type", "ev-form-description"]
    if "out_of_domain" in by:
        rows.append(Row("car", "Is it a car claim?", "warn", "We could not confirm that it concerns a car.",
                        "From your form", form))
        return final()
    rows.append(Row("car", "Is it a car claim?", "yes", "Yes, this is a car claim.", "From your form", form))

    # 2. covered by the policy?
    policy = f"Your policy {c.form.policy_id}"
    for code, text in WARN_POLICY.items():
        if code in by:
            rows.append(Row("policy", "Your policy covers this?", "warn", text, policy, cites(code)))
            return final()
    for code, text in NO_CODES.items():
        if code in by:
            rows.append(Row("policy", "Your policy covers this?", "no", text, policy, cites(code)))
            return final()
    kind = {"collision": "collision damage"}.get(c.form.incident_type, INCIDENT.get(c.form.incident_type, "it").lower())
    rows.append(Row("policy", "Your policy covers this?", "yes", f"Yes, {kind} is covered.", policy,
                    cites("coverage_active") or ["ev-policy-coverage"]))

    # 3. the needed documents?
    ev = c.evidence_store.evidences
    photos = [e for e in ev if e.source_type == "image"]
    files = ["ev-pdf-estimate-amount"] + [e.evidence_id for e in photos]
    if "missing_evidence" in by:
        text = "Not yet: no usable repair estimate was provided."
        if "damage_not_visible" in by:
            text += " The photos show no visible damage."
        rows.append(Row("docs", "Do we have the needed documents?", "warn", text, "Your files", cites("missing_evidence")))
        return final()
    if "extraction_issue" in by:
        rows.append(Row("docs", "Do we have the needed documents?", "warn",
                        "Some documents could not be fully read; a claims handler will confirm them.", "Your files", files))
    else:
        text = "Yes, photos and estimate are valid." if photos else "Yes, the repair estimate is valid."
        rows.append(Row("docs", "Do we have the needed documents?", "yes", text, "Your files", files))

    # 4. do they agree?
    if "material_contradictions" in by:
        rows.append(Row("agree", "Do the documents agree?", "warn", "Some details don't match and need checking.",
                        "Cross-check", cites("material_contradictions")))
        return final()
    if "consistency_review" in by:
        rows.append(Row("agree", "Do the documents agree?", "warn", "The photos don't clearly confirm the damage.",
                        "Cross-check", cites("consistency_review")))
        return final()
    rows.append(Row("agree", "Do the documents agree?", "yes", "Yes, details match.", "Cross-check",
                    cites("damage_consistent") or files))
    return final()


def main_reason(c: ClaimDetail) -> str:
    """The one reason shown in the decision banner."""
    rows, d = decision_rows(c), c.decision
    if not rows or d is None:
        return ""
    if outcome_of(c) == "covered":
        r = next((r for r in d.reasons if r.code == "coverage_active"), None)
        return r.text if r else "Your claim meets the terms of your policy."
    deciding = next((r for r in rows if r.mark in ("no", "warn")), None)
    return deciding.answer if deciding else "A claims handler will confirm this decision."


def amount_lines(c: ClaimDetail) -> tuple[str, list[tuple[str, float]]]:
    """(headline, [(label, EUR)]) from the decision values; the payout is the arbiter's eligible amount."""
    out, d = outcome_of(c), c.decision
    if out == "not_covered":
        return "0", []
    if out != "covered" or d is None or d.eligible_amount_eur is None:
        return "Not decided yet", []
    vals = {v.field: v.value for r in d.reasons if r.code == "deductible_applied" for v in r.values}
    lines = []
    if "amount_eur" in vals:
        lines.append(("Repair estimate", float(vals["amount_eur"])))
    if "deductible_eur" in vals:
        lines.append(("Deductible", -float(vals["deductible_eur"])))
    lines.append(("Your payout", float(d.eligible_amount_eur)))
    return f"{d.eligible_amount_eur:g}", lines


def _eur(x: float) -> str:
    sign = "-" if x < 0 else ""
    return f"{sign}EUR {abs(x):,.0f}" if float(x).is_integer() else f"{sign}EUR {abs(x):,.2f}"


def _date(iso: str) -> str:
    try:
        return date.fromisoformat(iso[:10]).strftime("%d %b %Y").lstrip("0")
    except ValueError:
        return iso


def render_report_pdf(c: ClaimDetail) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    out = outcome_of(c)
    styles = getSampleStyleSheet()
    body, small, h2 = styles["BodyText"], styles["Italic"], styles["Heading2"]
    p = lambda t, s=body: Paragraph(escape(str(t)), s)  # noqa: E731
    grid = TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                       ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d9e3f7")),
                       ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#0a1a5c"))])
    title = {"covered": "Your claim is covered", "not_covered": "Your claim is not covered",
             "review": "Our team will review your claim", None: "Your claim is being processed"}[out]

    story = [p("VeriClaim Mutual - Claim report", styles["Title"]),
             Table([[p("Claim number"), p(c.claim_id)], [p("Policy"), p(c.form.policy_id)],
                    [p("Incident"), p(f"{INCIDENT.get(c.form.incident_type, c.form.incident_type)}, "
                                      f"{_date(c.form.incident_date)}")],
                    [p("Submitted"), p(_date(c.created_at))]], colWidths=[110, 370], style=grid),
             Spacer(1, 10), p("Decision", h2), p(title, styles["Heading3"]), p(main_reason(c))]

    headline, lines = amount_lines(c)
    story += [Spacer(1, 6), p("The amount, explained", h2)]
    if lines:
        story.append(Table([[p(lbl), p(_eur(v))] for lbl, v in lines], colWidths=[240, 120], style=grid))
    else:
        story.append(p("EUR 0" if headline == "0" else headline))

    rows = decision_rows(c)
    if rows:
        mark = {"yes": "Yes", "no": "No", "warn": "To check", "final": "Result"}
        story += [Spacer(1, 6), p("How we decided", h2),
                  Table([[p(r.question), p(mark[r.mark]), p(r.answer), p(r.source)] for r in rows],
                        colWidths=[125, 45, 190, 135], style=grid)]

    evs = [e for e in c.evidence_store.evidences if e.source_type in CLIENT_SOURCES]
    if evs:
        story += [Spacer(1, 6), p("What we looked at", h2),
                  Table([[p(e.evidence_id), p(SOURCE[e.source_type]), p(e.claim)] for e in evs],
                        colWidths=[130, 80, 280], style=grid)]

    cited = set(c.decision.citations) if c.decision else set()
    clauses = [cl for cl in c.clauses if cl.clause_id in cited]
    if clauses:
        story += [Spacer(1, 6), p("Policy clauses cited (verbatim)", h2)]
        for cl in clauses:
            story += [p(f"{cl.clause_id} - {cl.title}", styles["Heading4"]), p(cl.text), Spacer(1, 4)]

    story += [Spacer(1, 14), p("VeriClaim Mutual is a fictional insurer. Research prototype on synthetic data. "
                               "Not a real insurance decision.", small)]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=f"VeriClaim Mutual - claim report {c.claim_id}",
                      leftMargin=48, rightMargin=48, topMargin=48, bottomMargin=48).build(story)
    return buf.getvalue()
