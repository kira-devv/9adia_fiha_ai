"""CitationValidator: three levels, two ID spaces. Never fixes anything: it only reports.

Level 1 (exists):   every ev-… is in the EvidenceStore, every C-.. is in the contract.
Level 2 (attached): every reason has >= 1 citation; the decision cites >= 1 clause.
Level 3 (supports): every stated value equals the cited evidence attribute; each reason cites a clause whose
                    rule matches its code. For free text: every cited ID is allowed, every EUR amount exists
                    in the cited evidence (or is the computed eligible amount), no accusatory wording.
"""

from __future__ import annotations

import re

from ..domain import Decision, EvidenceStore

CLAUSE_RULES: dict[str, set[str]] = {
    "coverage_active": {"C-01"}, "damage_consistent": {"C-01"}, "consistency_review": {"C-01"},
    "outside_policy_period": {"C-01"}, "coverage_missing": {"C-01", "C-02"}, "exclusion_mechanical": {"C-02"},
    "missing_evidence": {"C-03"}, "damage_not_visible": {"C-03"}, "out_of_domain": {"C-03"},
    "policy_missing": {"C-03"}, "no_clause_for_type": {"C-03"}, "extraction_issue": {"C-03"},
    "material_contradictions": {"C-04"}, "deductible_applied": {"C-05"},
}
ID_RX = re.compile(r"\b(ev-[a-z0-9]+(?:-[a-z0-9]+)*|C-\d{2})\b")
EUR_RX = re.compile(r"(\d[\d\s.,]*\d|\d)\s*(?:EUR|€|euros?)", re.I)
FORBIDDEN = re.compile(r"\b(fraud\w*|fraude\w*|frauduleu\w*|liar|menteur|criminal|escroc\w*)\b", re.I)


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 0.01
    return a == b


def validate_decision(d: Decision, store: EvidenceStore, contract_ids: set[str]) -> list[str]:
    errs: list[str] = []
    ev_ids = store.ids()
    # level 1
    for r in d.reasons:
        for c in r.citations:
            if c.startswith("ev-") and c not in ev_ids:
                errs.append(f"L1 unknown evidence id {c} (reason {r.code})")
            elif c.startswith("C-") and c not in contract_ids:
                errs.append(f"L1 unknown clause id {c} (reason {r.code})")
            elif not (c.startswith("ev-") or c.startswith("C-")):
                errs.append(f"L1 malformed citation {c!r}")
    for c in d.citations:
        if not any(c in r.citations for r in d.reasons):
            errs.append(f"L2 decision citation {c} is not attached to any reason")
    # level 2
    if not d.reasons:
        errs.append("L2 decision has no reasons")
    for r in d.reasons:
        if not r.citations:
            errs.append(f"L2 reason {r.code} has no citation")
    if not any(c.startswith("C-") for c in d.citations):
        errs.append("L2 decision cites no contract clause")
    # level 3
    for r in d.reasons:
        for v in r.values:
            if v.evidence_id is None:
                continue
            if v.evidence_id not in r.citations:
                errs.append(f"L3 reason {r.code} states {v.field} from {v.evidence_id} without citing it")
                continue
            e = store.get(v.evidence_id)
            if e is None:
                continue  # already reported at L1
            if v.field not in e.attributes:
                errs.append(f"L3 {v.evidence_id} has no attribute {v.field} (reason {r.code})")
            elif not _same(e.attributes[v.field], v.value):
                errs.append(f"L3 reason {r.code} states {v.field}={v.value!r} but {v.evidence_id} says "
                            f"{e.attributes[v.field]!r}")
        allowed = CLAUSE_RULES.get(r.code)
        cited = {c for c in r.citations if c.startswith("C-")}
        if allowed is None:
            errs.append(f"L3 unknown reason code {r.code}")
        elif not cited:
            errs.append(f"L2 reason {r.code} cites no contract clause (needs one of {sorted(allowed)})")
        elif not (cited & allowed):
            errs.append(f"L3 reason {r.code} cites {sorted(cited)} but needs one of {sorted(allowed)}")
    return errs


def _numbers(obj) -> set[float]:
    out: set[float] = set()
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        out.add(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            out |= _numbers(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out |= _numbers(v)
    return out


def _parse_amount(s: str) -> float | None:
    s = re.sub(r"\s", "", s)
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def validate_text(text: str, d: Decision, store: EvidenceStore) -> list[str]:
    """Validate an LLM-written explanation against the decision it explains."""
    errs: list[str] = []
    if not text or len(text.strip()) < 20:
        return ["explanation is empty or too short"]
    allowed = set(d.citations)
    found = ID_RX.findall(text)
    if not found:
        errs.append("L2 explanation cites no ID")
    for i in found:
        if i not in allowed:
            kind = "evidence" if i.startswith("ev-") else "clause"
            where = "not in the EvidenceStore" if (i.startswith("ev-") and i not in store.ids()) else "not cited by the decision"
            errs.append(f"L1 explanation cites unknown {kind} id {i} ({where})")
    known = set()
    for c in d.citations:
        e = store.get(c)
        if e:
            known |= _numbers(e.attributes)
    if d.eligible_amount_eur is not None:
        known.add(float(d.eligible_amount_eur))
    for m in EUR_RX.findall(text):
        v = _parse_amount(m)
        if v is not None and not any(abs(v - k) < 0.01 for k in known):
            errs.append(f"L3 explanation states {m.strip()} EUR, which no cited evidence supports")
    if FORBIDDEN.search(text):
        errs.append("explanation uses accusatory wording (fraud is never stated as a fact)")
    return errs
