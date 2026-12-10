"""Contract RAG: section-aware split (## Clause C-xx), hybrid BM25 + embeddings, verbatim clause text.

A rule proposes candidate clauses from EvidenceStore facts; hybrid retrieval scores them and may add a clause
the rule missed (selected_by="rag"). recall@k (are the rule clauses in the retrieval top-k?) is reported by eval.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from ..domain import Clause, EvidenceStore
from ..domain.vocab import DEGRADED_ERROR_CODES, fold
from ..infra.llm_gateway import LLMGateway

CLAUSE_RX = re.compile(r"^## Clause (C-\d{2}) - (.+?)\n(.*?)(?=^## |\Z)", re.M | re.S)
RAG_ADD_THRESHOLD = 0.85
  # hybrid score above which RAG adds a clause the rule did not propose


def parse_contract(text: str) -> list[Clause]:
    return [Clause(clause_id=m.group(1), title=m.group(2).strip(), text=m.group(3).strip())
            for m in CLAUSE_RX.finditer(text)]


def _tok(s: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", fold(s))


class ContractIndex:
    def __init__(self, contract_path: Path):
        self.clauses = parse_contract(contract_path.read_text(encoding="utf-8"))
        self.ids = {c.clause_id for c in self.clauses}
        self._bm25 = BM25Okapi([_tok(f"{c.title} {c.text}") for c in self.clauses])

    def clause_texts(self) -> list[str]:
        return [f"{c.title}. {c.text}" for c in self.clauses]

    async def warm(self, llm: LLMGateway) -> bool:
        """Embed the clauses once at startup (the gateway keeps them in memory), so no claim waits for them.
        Never blocks startup: on failure the first claim embeds them, or RAG falls back to BM25."""
        try:
            await llm.embed(self.clause_texts())
            return True
        except Exception:
            return False

    def get(self, cid: str) -> Clause | None:
        return next((c for c in self.clauses if c.clause_id == cid), None)

    async def search(self, llm: LLMGateway, query: str) -> list[tuple[Clause, float]]:
        bm = [float(b) for b in self._bm25.get_scores(_tok(query))]
        mx = max(bm) or 1.0
        bm = [b / mx for b in bm]
        try:
            vecs = await llm.embed([query, *self.clause_texts()])
            q = vecs[0]
            cos = [sum(a * b for a, b in zip(q, v)) / ((math.sqrt(sum(a * a for a in q)) or 1)
                                                       * (math.sqrt(sum(b * b for b in v)) or 1)) for v in vecs[1:]]
        except Exception:  # embeddings unavailable -> BM25 only
            cos = [0.0] * len(self.clauses)
        scored = [(c, round(float(0.5 * b + 0.5 * max(cs, 0.0)), 3)) for c, b, cs in zip(self.clauses, bm, cos)]
        return sorted(scored, key=lambda x: -x[1])


def rule_candidates(store: EvidenceStore, gated_exclusion: bool, missing_evidence: bool) -> list[str]:
    ev = {e.evidence_id: e for e in store.evidences}
    itype = (ev.get("ev-form-incident-type").attributes.get("incident_type")
             if ev.get("ev-form-incident-type") else None)
    out: list[str] = []
    if itype == "mechanical_failure":
        out.append("C-02")
    elif itype == "collision":
        out.append("C-01")
    codes = {e.code for e in store.errors}
    # C-03: missing evidence, unreadable files, out-of-domain, no policy, or an incident type with no clause
    if (missing_evidence or codes & DEGRADED_ERROR_CODES or "out_of_domain" in codes
            or itype not in ("collision", "mechanical_failure")):
        out.append("C-03")
    if not gated_exclusion and (store.fraud.signals or store.consistency.status == "inconsistent"):
        out.append("C-04")
    # C-05 whenever the arbiter can reach "covered": collision, no gate, estimate present, low risk, consistent
    # (a low-weight indicator such as prior claims alone keeps the risk low and the claim payable)
    if (not gated_exclusion and not missing_evidence and itype == "collision" and store.fraud.risk_level == "low"
            and store.consistency.status == "consistent"):
        out.append("C-05")
    if not out:
        out.append("C-03")  # nothing applies cleanly -> evidence/human review clause
    return out


def build_query(store: EvidenceStore, gated_exclusion: bool = False, missing_evidence: bool = False) -> str:
    """Query built from facts, expanded with the situation the facts describe (no clause IDs)."""
    parts = [e.claim for e in store.evidences if e.source_type in ("form", "contract")]
    parts += store.consistency.issues
    if gated_exclusion:
        parts.append("mechanical failure without collision excluded from coverage")
    if missing_evidence:
        parts.append("missing evidence of the damage requires human review")
    if store.fraud.signals or store.consistency.status == "inconsistent":
        parts.append("material contradictions between declared date, damage, repair estimate and history")
    return " ".join(parts)[:2000]


async def retrieve(index: ContractIndex, llm: LLMGateway, store: EvidenceStore, *, gated_exclusion: bool,
                   missing_evidence: bool, k: int = 3) -> tuple[list[Clause], dict]:
    """Returns (clauses for the arbiter, retrieval stats for eval)."""
    rule = rule_candidates(store, gated_exclusion, missing_evidence)
    ranked = await index.search(llm, build_query(store, gated_exclusion, missing_evidence))
    score = {c.clause_id: s for c, s in ranked}
    topk = [c.clause_id for c, _ in ranked[:k]]
    out = []
    for cid in rule:
        c = index.get(cid)
        if c:
            out.append(c.model_copy(update={"score": score.get(cid, 0.0),
                                            "selected_by": "rule+rag" if cid in topk else "rule"}))
    for c, s in ranked[:k]:
        if c.clause_id not in rule and s >= RAG_ADD_THRESHOLD:
            out.append(c.model_copy(update={"score": s, "selected_by": "rag"}))
    stats = {"rule": rule, "topk": topk, "recall_at_k": (sum(c in topk for c in rule) / len(rule)) if rule else 1.0}
    return out, stats
