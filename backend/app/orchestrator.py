"""Orchestrator: a static graph written in code (no LLM decides the steps).

reading_claim        Intake + FormAgent
analyzing_photos     asyncio.gather(ImageAgent, DocAgent)
checking_policy      PolicyAgent + history
verifying_consistency ConsistencyAuditor -> FraudAggregator -> contract RAG
preparing_result     blind Arbiter -> CitationValidator -> explanation (regenerate once) -> letter

Every agent returns AgentOutput and never raises past this module; any unexpected exception becomes a
PipelineError, the partial EvidenceStore is kept, and the graph always reaches `done`.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .agents import doc_agent, form_agent, history_agent, image_agent, intake, policy_agent
from .config import Settings
from .domain import (
    AgentOutput,
    ClaimDetail,
    ClaimForm,
    ClaimInput,
    Decision,
    DecisionEvent,
    DoneEvent,
    ErrorEvent,
    EvidenceEvent,
    EvidenceStore,
    FileInfo,
    PipelineError,
    Policy,
    Rejection,
    StepEvent,
    StepStatus,
    StoredFile,
    TimelineEntry,
)
from .domain.vocab import INCIDENT_TO_COVERAGE
from .infra.db import Database
from .infra.events import EventBus
from .infra.llm_gateway import LLMGateway, current_claim, now_iso
from .infra.storage import Storage
from .normalize import resolve_policy
from .reasoning import arbiter, consistency, fraud, letter, rag, tabular, validator

STEPS = [
    ("reading_claim", "We're checking the information you provided."),
    ("analyzing_photos", "Our system is reviewing your car photos and documents..."),
    ("checking_policy", "Checking your policy."),
    ("verifying_consistency", "Cross-checking dates, amounts and damage."),
    ("preparing_result", "Preparing your decision and letter."),
]
STATUS_PRIORITY = ["citation_invalid", "invalid_input", "extraction_failed", "low_quality", "needs_human_review", "ok"]
ERROR_TO_STATUS = {"citation_invalid": "citation_invalid", "invalid_input": "invalid_input",
                   "out_of_domain": "invalid_input", "extraction_failed": "extraction_failed",
                   "llm_unavailable": "extraction_failed",  # both providers down: kit status, own error code
                   "low_quality": "low_quality",
                   "needs_human_review": "needs_human_review"}


@dataclass
class Services:
    settings: Settings
    db: Database
    bus: EventBus
    llm: LLMGateway
    contract: rag.ContractIndex
    storage: Storage


def new_claim_id() -> str:
    return f"VC-{datetime.now(UTC):%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def file_url(claim_id: str, file_id: str) -> str:
    return f"/api/claims/{claim_id}/files/{file_id}"


def to_file_info(claim_id: str, f: StoredFile) -> FileInfo:
    return FileInfo(file_id=f.file_id, original_name=f.original_name, kind=f.kind, content_type=f.content_type,
                    size_bytes=f.size_bytes, status=f.status, message=f.message, url=file_url(claim_id, f.file_id))


async def create_claim(svc: Services, claim_id: str, form: ClaimForm, files: list[StoredFile], *,
                       source: str = "upload", sample_id: str | None = None, inline_policy: Policy | None = None,
                       notes: list[str] | None = None) -> ClaimDetail:
    ts = now_iso()
    inp = ClaimInput(claim_id=claim_id, form=form, files=files, inline_policy=inline_policy, source=source)
    detail = ClaimDetail(
        claim_id=claim_id, created_at=ts, updated_at=ts, source=source, sample_id=sample_id, form=form,
        files=[to_file_info(claim_id, f) for f in files], evidence_store=EvidenceStore(claim_id=claim_id),
        steps=[StepStatus(step=s) for s, _ in STEPS],
        timeline=[TimelineEntry(key="submitted", label="Claim submitted", ts=ts)],
        normalization_notes=notes or [])
    await svc.db.insert_claim(detail, inp)
    return detail


def worst_status(store: EvidenceStore, decision: Decision | None) -> str:
    found = {ERROR_TO_STATUS.get(e.code, "needs_human_review") for e in store.errors}
    if decision and decision.route != "automatic":
        found.add("needs_human_review")
    for s in STATUS_PRIORITY:
        if s in found:
            return s
    return "ok"


class _Run:
    def __init__(self, svc: Services, detail: ClaimDetail, inp: ClaimInput):
        self.svc, self.detail, self.inp = svc, detail, inp
        self.store = EvidenceStore(claim_id=detail.claim_id)
        self.cid = detail.claim_id

    async def step(self, name: str, state: str, message: str) -> None:
        ts = now_iso()
        for s in self.detail.steps:
            if s.step == name:
                s.state, s.message, s.ts = state, message, ts
        await self.svc.bus.publish(self.cid, "step", StepEvent(step=name, state=state, message=message, ts=ts))

    async def add(self, out: AgentOutput) -> None:
        for e in out.evidences:
            if self.store.get(e.evidence_id) is None:
                self.store.evidences.append(e)
                await self.svc.bus.publish(self.cid, "evidence", EvidenceEvent(evidence=e, ts=now_iso()))
        for err in out.errors:
            self.store.errors.append(err)
            await self.svc.bus.publish(self.cid, "error", ErrorEvent(error=err, ts=now_iso()))
        self.store.rejections += out.rejections

    async def error(self, stage: str, exc: Exception) -> None:
        await self.add(AgentOutput(errors=[PipelineError(
            code="extraction_failed", stage=stage, message=f"Unexpected error in {stage}: {type(exc).__name__}: "
                                                           f"{str(exc)[:200]}")]))

    async def checkpoint(self) -> None:
        self.detail.evidence_store = self.store
        self.detail.updated_at = now_iso()
        await self.svc.db.save_claim(self.detail)

    async def run_step(self, idx: int, coro_fn, done_msg) -> None:
        name, running_msg = STEPS[idx]
        await self.step(name, "running", running_msg)
        try:
            await coro_fn()
            await self.step(name, "done", done_msg() if callable(done_msg) else done_msg)
        except Exception as e:  # the graph always continues
            await self.error({0: "intake", 1: "image", 2: "policy", 3: "consistency", 4: "arbiter"}[idx], e)
            await self.step(name, "failed", "This step could not be completed; a reviewer will check it.")
        await self.checkpoint()


async def run_pipeline(svc: Services, claim_id: str) -> ClaimDetail | None:
    detail = await svc.db.get_claim(claim_id)
    inp = await svc.db.get_input(claim_id)
    if detail is None or inp is None:
        return None
    token = current_claim.set(claim_id)
    t0 = time.perf_counter()
    r = _Run(svc, detail, inp)
    s = svc.settings
    detail.pipeline_state = "running"
    await svc.db.save_claim(detail)
    ctx: dict = {}

    # ---------------------------------------------------------------- 1. reading_claim
    async def reading():
        out, ood = await intake.run(inp, svc.llm)
        ctx["ood"] = ood
        await r.add(out)
        await r.add(form_agent.run(inp.form))

    await r.run_step(0, reading, lambda: "Claim information read." if not ctx.get("ood")
                     else "This claim does not appear to concern a vehicle.")

    # step 3's work (policy + history), defined here so it can start together with step 2
    async def policy_work() -> list[AgentOutput]:
        pol, notes = resolve_policy(inp.form.policy_id, inp.inline_policy)
        detail.normalization_notes += [n for n in notes if n not in detail.normalization_notes]
        ctx["policy"] = pol
        outs = [policy_agent.run(inp.form, pol)]
        if inp.source == "upload":
            since = (datetime.now(UTC) - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%S")
            prior = await svc.db.prior_claims(inp.form.policy_id, claim_id, since)
            outs.append(history_agent.run(inp.form.policy_id, prior))
        return outs

    # ---------------------------------------------------------------- 2. analyzing_photos
    async def analyzing():
        (img, doc_photos), doc = await asyncio.gather(image_agent.run(svc.llm, inp.files),
                                                      doc_agent.run(svc.llm, inp.files))
        await r.add(img)
        await r.add(doc)
        if doc_photos:  # photos of a paper estimate -> DocAgent's visual (Gemini) path
            n_docs = sum(f.kind == "document" and f.status == "ok" for f in inp.files)
            await r.add(await doc_agent.run(svc.llm, doc_photos, start=n_docs + 1, photos=True))
        # dossier completeness, known only once photos were classified (an estimate may be photographed)
        if inp.files and not any(f.kind == "document" for f in inp.files) and not doc_photos:
            await r.add(AgentOutput(errors=[PipelineError(
                code="invalid_input", stage="intake",
                message="Incomplete file: no repair estimate was provided (C-03).")]))

    # step 3's work needs neither the photos nor the estimate: it runs while step 2 waits for the models, and its
    # evidence is published only after step 2 is done, so the SSE order stays 1 -> 5 (PIPELINE_CONCURRENCY)
    policy_task = asyncio.create_task(policy_work()) if s.pipeline_concurrency else None
    await r.run_step(1, analyzing, lambda: f"{sum(e.source_type == 'image' for e in r.store.evidences)} photo(s) "
                                           f"and {sum(e.evidence_id.endswith('estimate-amount') for e in r.store.evidences)}"
                                           f" estimate(s) analysed.")

    # ---------------------------------------------------------------- 3. checking_policy
    async def policy():
        for out in await (policy_task or policy_work()):
            await r.add(out)

    await r.run_step(2, policy, lambda: "Policy checked." if ctx.get("policy") else "Policy not found.")

    # ---------------------------------------------------------------- 4. verifying_consistency
    async def verifying():
        cons, findings = consistency.audit(r.store)
        r.store.consistency = cons
        pol: Policy | None = ctx.get("policy")
        itype = inp.form.incident_type
        valid = (r.store.get("ev-policy-validity").attributes.get("valid_on_incident_date")
                 if r.store.get("ev-policy-validity") else None)
        gate = bool(pol) and (itype == "mechanical_failure"
                              or (INCIDENT_TO_COVERAGE.get(itype) is not None
                                  and INCIDENT_TO_COVERAGE[itype] not in pol.coverage)
                              or valid is False)
        missing = r.store.get("ev-pdf-estimate-amount") is None
        tab = tabular.assess(r.store, detail.created_at)
        if tab and s.fraud_tabular_in_score and not gate and not missing:
            await r.add(AgentOutput(evidences=[tabular.evidence(tab, used=True)]))
        r.store.fraud = fraud.aggregate(r.store, findings, coverage_gate=gate, critical_missing=missing,
                                        medium=s.fraud_medium_threshold, high=s.fraud_high_threshold,
                                        tabular=tab, tabular_in_score=s.fraud_tabular_in_score)
        clauses, stats = await rag.retrieve(svc.contract, svc.llm, r.store, gated_exclusion=gate,
                                            missing_evidence=missing)
        detail.clauses = clauses
        ctx["rag"] = stats
        detail.timeline.append(TimelineEntry(key="analysis_completed", label="Analysis completed", ts=now_iso()))

    await r.run_step(3, verifying, lambda: f"Consistency: {r.store.consistency.status}.")

    # ---------------------------------------------------------------- 5. preparing_result
    async def preparing():
        validated = EvidenceStore.model_validate(r.store.model_dump())  # the arbiter only gets validated data
        decision = arbiter.decide(validated, detail.clauses, min_confidence_auto=s.min_confidence_auto)
        errs = validator.validate_decision(decision, validated, svc.contract.ids)
        if errs:
            r.store.rejections.append(Rejection(stage="arbiter", attempt=1, output=decision.model_dump(mode="json"),
                                                errors=errs, ts=now_iso()))
            await r.add(AgentOutput(errors=[PipelineError(code="citation_invalid", stage="validator",
                                                          message="; ".join(errs)[:500])]))
            decision = Decision(decision="undetermined", route="human_review", confidence=0.0,
                                needs_human_review=True, explanation_source="template",
                                explanation=letter.fallback_text("validator_rejected", inp.form.language))
        else:
            ex = await letter.write_explanation(svc.llm, decision, validated, inp.form.language)
            r.store.rejections += ex.rejections
            decision.explanation, decision.explanation_source = ex.text, ex.source
            decision.regenerations = ex.regenerations
            if ex.citation_invalid:
                decision.route, decision.needs_human_review = "human_review", True
                await r.add(AgentOutput(errors=[PipelineError(
                    code="citation_invalid", stage="validator",
                    message="The written explanation cited invalid evidence twice; it was rejected and replaced by "
                            "the template explanation.")]))
        detail.decision = decision
        detail.letter = letter.build_letter(claim_id, inp.form, decision, decision.explanation,
                                            decision.explanation_source)

    await r.run_step(4, preparing, "Your result is ready.")

    # ---------------------------------------------------------------- finish (always)
    try:
        if detail.decision is None:
            detail.decision = Decision(decision="undetermined", route="human_review", confidence=0.0,
                                       needs_human_review=True,
                                       explanation=letter.fallback_text("not_processed", inp.form.language))
        r.store.status = worst_status(r.store, detail.decision)
        detail.status = r.store.status
        detail.evidence_store = r.store
        detail.pipeline_state = "done"
        detail.timeline.append(TimelineEntry(key="decision_ready", label="Decision ready", ts=now_iso()))
        cost, calls = await svc.db.claim_cost(claim_id)
        detail.metrics.latency_ms = int((time.perf_counter() - t0) * 1000)
        detail.metrics.cost_usd = round(cost, 6)
        detail.metrics.llm_calls = calls
        detail.metrics.regenerations = detail.decision.regenerations
        if ctx.get("rag"):
            detail.metrics.rag_recall_at_k = round(float(ctx["rag"]["recall_at_k"]), 4)
            detail.metrics.rag_k = len(ctx["rag"]["topk"])
        detail.updated_at = now_iso()
        await svc.db.save_claim(detail)
        d = detail.decision
        await svc.bus.publish(claim_id, "decision", DecisionEvent(
            decision=d.decision, route=d.route, risk_level=r.store.fraud.risk_level, fraud_score=r.store.fraud.score,
            eligible_amount_eur=d.eligible_amount_eur, confidence=d.confidence, ts=now_iso()))
    finally:
        await svc.bus.publish(claim_id, "done", DoneEvent(
            claim_id=claim_id, status=detail.status, decision=detail.decision.decision if detail.decision else None,
            route=detail.decision.route if detail.decision else None, ts=now_iso()))
        current_claim.reset(token)
    return detail
