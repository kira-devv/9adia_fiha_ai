import { Check, ClipboardList, Code2, Loader2, MessageSquareWarning, Pencil } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import { ApiFailure, api } from "../api/client";
import type { ClaimDetail, DecisionValue, ReviewAction, Route } from "../api/types";
import CitationDrawer from "../components/CitationDrawer";
import ClaimResult from "../components/ClaimResult";
import { ErrorState, InfoBanner, Loading, Pill } from "../components/ui";
import AgentHeader from "../design/AgentHeader";
import { DECISION_LABEL, RISK_LABEL, RISK_STYLE, ROUTE_LABEL, STATUS_LABEL, fmtDateTime } from "../lib/format";

function Section({ title, icon, children, count }: { title: string; icon?: ReactNode; children: ReactNode; count?: number }) {
  return (
    <section className="card p-6">
      <h3 className="flex items-center gap-2 text-lg font-bold">{icon}{title}{count !== undefined && <span className="text-sm font-medium text-navy-soft">({count})</span>}</h3>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function ReviewPanel({ claim, onDone }: { claim: ClaimDetail; onDone: (c: ClaimDetail) => void }) {
  const [reviewer, setReviewer] = useState(() => localStorage.getItem("vc-reviewer") ?? "");
  const [comment, setComment] = useState("");
  const [od, setOd] = useState<DecisionValue>("covered");
  const [orr, setOrr] = useState<Route>("automatic");
  const [busy, setBusy] = useState<ReviewAction | null>(null);
  const [error, setError] = useState<string | null>(null);

  const act = async (action: ReviewAction) => {
    if (!reviewer.trim()) { setError("Enter your name first."); return; }
    setBusy(action); setError(null);
    localStorage.setItem("vc-reviewer", reviewer.trim());
    try {
      onDone(await api.review(claim.claim_id, {
        action, comment, reviewer: reviewer.trim(),
        ...(action === "override" ? { override_decision: od, override_route: orr } : {}),
      }));
      setComment("");
    } catch (e) {
      setError(e instanceof ApiFailure ? e.body.message : "Review failed");
    } finally { setBusy(null); }
  };

  return (
    <section className="card p-6 ring-2 ring-royal/20">
      <h3 className="flex items-center gap-2 text-lg font-bold"><ClipboardList className="h-5 w-5 text-royal" /> Review decision</h3>
      {claim.review && (
        <div className="mt-3"><InfoBanner>
          Last review: <b>{claim.review.action}</b> by {claim.review.reviewer} on {fmtDateTime(claim.review.ts)}
          {claim.review.override_decision && <> → {DECISION_LABEL[claim.review.override_decision]} / {claim.review.override_route ? ROUTE_LABEL[claim.review.override_route] : ""}</>}
          {claim.review.comment && <> · “{claim.review.comment}”</>}
        </InfoBanner></div>
      )}
      <div className="mt-4 grid gap-4">
        <div><label className="label" htmlFor="rv">Reviewer</label><input id="rv" className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Your name" maxLength={100} /></div>
        <div><label className="label" htmlFor="cm">Comment</label><input id="cm" className="input" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="What did you check?" maxLength={2000} /></div>
      </div>
      <div className="mt-4 flex flex-wrap items-end gap-3">
        <button className="btn-primary" onClick={() => act("approve")} disabled={!!busy}>{busy === "approve" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />} Approve</button>
        <button className="btn-outline" onClick={() => act("request_info")} disabled={!!busy}>{busy === "request_info" ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessageSquareWarning className="h-4 w-4" />} Request info</button>
        <div className="flex flex-wrap items-end gap-2 rounded-2xl bg-sky-tint/60 p-2">
          <select className="input w-36 py-2" value={od} onChange={(e) => setOd(e.target.value as DecisionValue)} aria-label="Override decision">
            <option value="covered">Covered</option><option value="not_covered">Not covered</option><option value="undetermined">Undetermined</option>
          </select>
          <select className="input w-36 py-2" value={orr} onChange={(e) => setOrr(e.target.value as Route)} aria-label="Override route">
            <option value="automatic">Close (automatic)</option><option value="human_review">Keep in review</option>
          </select>
          <button className="btn-outline py-2" onClick={() => act("override")} disabled={!!busy}>{busy === "override" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Pencil className="h-4 w-4" />} Override</button>
        </div>
      </div>
      {error && <p className="mt-2 text-sm font-medium text-rose-600">{error}</p>}
      <p className="mt-3 text-xs text-navy-soft">The pipeline output is never changed; your review is stored next to it.</p>
    </section>
  );
}

export default function AgentDetail() {
  const { id } = useParams();
  const [claim, setClaim] = useState<ClaimDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [raw, setRaw] = useState(false);
  const [mode, setMode] = useState<string>("");
  useEffect(() => { api.health().then((h) => setMode(h.llm_mode)).catch(() => {}); }, []);

  const load = useCallback(() => {
    if (!id) return;
    api.getClaim(id).then((c) => { setClaim(c); setError(null); }).catch((e) => setError(e.message));
  }, [id]);
  useEffect(load, [load]);
  useEffect(() => {
    if (!claim || claim.pipeline_state === "done") return;
    const t = window.setInterval(load, 2000);
    return () => window.clearInterval(t);
  }, [claim, load]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!claim) return <Loading />;
  const d = claim.decision;
  const es = claim.evidence_store;
  // mock answers recorded on this claim win over the server's current mode (a claim keeps the mode it ran in)
  const llmMode = es.evidences.some((e) => e.mock) ? "mock" : mode;

  return (
    <div>
      <AgentHeader
        title={claim.claim_id}
        back={{ to: "/agent", label: "Review queue" }}
        subtitle={<>Policy {claim.form.policy_id} · submitted {fmtDateTime(claim.created_at)}{claim.sample_id && ` · demo ${claim.sample_id}`}</>}
        actions={<>
            {llmMode && (
              <Pill className={llmMode === "live" ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-amber-100 text-amber-900 ring-amber-300"}>
                {llmMode === "live" ? "Live models" : "Mock models (no AI calls)"}
              </Pill>
            )}
            {d && <Pill className="bg-sky-tint text-royal ring-blue-200">{DECISION_LABEL[d.decision]}</Pill>}
            {d && <Pill className="bg-sky-tint text-royal ring-blue-200">{ROUTE_LABEL[d.route]}</Pill>}
            <Pill className={RISK_STYLE[es.fraud.risk_level]}>Risk {RISK_LABEL[es.fraud.risk_level]} · {es.fraud.score.toFixed(2)}</Pill>
            <Pill className={claim.status === "ok" ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-amber-50 text-amber-800 ring-amber-200"}>{STATUS_LABEL[claim.status]}</Pill>
        </>}
      />

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
      <div className="min-w-0 space-y-6">
      <section className="card p-6">
        <h3 className="text-lg font-bold">Run summary</h3>
        <dl className="mt-4 grid grid-cols-2 gap-4 text-sm sm:grid-cols-3 xl:grid-cols-6">
          {[
            ["Confidence", d ? `${Math.round(d.confidence * 100)}%` : "—"],
            ["Latency", `${(claim.metrics.latency_ms / 1000).toFixed(1)} s`],
            ["Cost", `$${claim.metrics.cost_usd.toFixed(5)}`],
            ["LLM calls", String(claim.metrics.llm_calls)],
            [`Clause recall@${claim.metrics.rag_k || 3}`, claim.metrics.rag_recall_at_k == null ? "—" : `${Math.round(claim.metrics.rag_recall_at_k * 100)}%`],
            ["Explanation", d ? `${d.explanation_source}${d.regenerations ? ` · ${d.regenerations} regen.` : ""}` : "—"],
          ].map(([k, v]) => <div key={k}><dt className="text-navy-soft">{k}</dt><dd className="font-bold">{v}</dd></div>)}
        </dl>
        {es.fraud.note && <p className="mt-4 text-sm text-navy-soft">{es.fraud.note}</p>}
        {es.fraud.tabular && (
          <p className="mt-3 text-sm text-navy-soft" title={Object.entries(es.fraud.tabular.features).map(([k, v]) => `${k}: ${v}`).join("\n")}>
            <span className="font-semibold text-navy">Tabular model (information): {es.fraud.tabular.score.toFixed(2)}
              {es.fraud.tabular.high ? " · top 10 % band" : ""}.</span>{" "}
            {es.fraud.tabular.note} Population mismatch: trained on US claims from 1994–1996, not on VeriClaim claims.
          </p>
        )}
      </section>

      {d && (
        <Section title="Arbiter reasons" count={d.reasons.length}>
          <ul className="space-y-3">
            {d.reasons.map((r, i) => (
              <li key={i} className="rounded-2xl bg-sky-tint/50 p-4">
                <p className="font-mono text-xs text-navy-soft">{r.code}</p>
                <p className="mt-1">{r.text}</p>
                <div className="mt-2 flex flex-wrap gap-1">{r.citations.map((c) => <button key={c} className="chip py-0.5 text-xs" onClick={() => setOpen(c)}>{c}</button>)}</div>
                {r.values.length > 0 && <p className="mt-2 font-mono text-xs text-navy-soft">{r.values.map((v) => `${v.field}=${JSON.stringify(v.value)} (${v.evidence_id})`).join(" · ")}</p>}
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="EvidenceStore" count={es.evidences.length}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-navy-soft"><tr><th className="py-2 pr-3">ID</th><th className="pr-3">Source</th><th className="pr-3">Claim</th><th className="pr-3">Conf.</th><th>Agent</th></tr></thead>
            <tbody>
              {es.evidences.map((e) => (
                <tr key={e.evidence_id} className="cursor-pointer border-t border-blue-50 align-top hover:bg-sky-tint/40" onClick={() => setOpen(e.evidence_id)}>
                  <td className="py-2 pr-3 font-mono text-xs font-semibold text-royal">{e.evidence_id}</td>
                  <td className="pr-3">{e.source_type}</td>
                  <td className="pr-3">{e.claim}</td>
                  <td className="pr-3">{Math.round(e.confidence * 100)}%</td>
                  <td className="text-xs">{e.agent}{e.mock && " (mock)"}{e.attributes.model ? ` · ${String(e.attributes.model)}` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="Retrieved contract clauses" count={claim.clauses.length}>
        <ul className="space-y-2">{claim.clauses.map((c) => (
          <li key={c.clause_id} className="cursor-pointer rounded-xl p-3 ring-1 ring-blue-100 hover:bg-sky-tint/40" onClick={() => setOpen(c.clause_id)}>
            <span className="font-mono font-semibold text-royal">{c.clause_id}</span> {c.title} <span className="text-xs text-navy-soft">· {c.selected_by} · score {c.score.toFixed(2)}</span>
          </li>))}</ul>
      </Section>

      <Section title="Consistency issues" count={es.consistency.issues.length}>
        <p className="mb-2 text-sm">Status: <b>{es.consistency.status}</b></p>
        <ul className="list-disc space-y-1 pl-5 text-sm">{es.consistency.issues.map((i) => <li key={i}>{i}</li>)}</ul>
      </Section>

      <Section title="Pipeline errors" count={es.errors.length}>
        {es.errors.length === 0 ? <p className="text-sm text-navy-soft">None.</p> : (
          <ul className="space-y-2 text-sm">{es.errors.map((e, i) => <li key={i} className="rounded-xl bg-amber-50 p-3 ring-1 ring-amber-200"><span className="font-mono text-xs font-semibold">{e.code} · {e.stage}</span><p>{e.message}</p></li>)}</ul>
        )}
      </Section>

      <Section title="Rejected outputs (kept visible)" count={es.rejections.length}>
        {es.rejections.length === 0 ? <p className="text-sm text-navy-soft">None: every output passed validation.</p> : (
          <ul className="space-y-3 text-sm">{es.rejections.map((r, i) => (
            <li key={i} className="rounded-xl bg-rose-50 p-3 ring-1 ring-rose-200">
              <p className="font-mono text-xs font-semibold">{r.stage} · attempt {r.attempt} · {fmtDateTime(r.ts)}</p>
              <ul className="mt-1 list-disc pl-5 text-rose-700">{r.errors.map((e) => <li key={e}>{e}</li>)}</ul>
              <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-2 text-xs">{typeof r.output === "string" ? r.output : JSON.stringify(r.output, null, 2)}</pre>
            </li>))}</ul>
        )}
      </Section>

      {claim.normalization_notes.length > 0 && (
        <Section title="Normalisation notes"><ul className="list-disc pl-5 text-sm">{claim.normalization_notes.map((n) => <li key={n}>{n}</li>)}</ul></Section>
      )}

      <Section title="Raw JSON" icon={<Code2 className="h-5 w-5 text-royal" />}>
        <button className="btn-ghost text-sm" onClick={() => setRaw((r) => !r)}>{raw ? "Hide" : "Show"} full claim JSON</button>
        {raw && <pre className="mt-3 max-h-[32rem] overflow-auto rounded-2xl bg-navy p-4 text-xs text-blue-50">{JSON.stringify(claim, null, 2)}</pre>}
      </Section>

      </div>
      <aside className="space-y-6 lg:sticky lg:top-4">
        {claim.pipeline_state === "done" ? <ReviewPanel claim={claim} onDone={setClaim} /> : <InfoBanner>Processing… this page refreshes automatically.</InfoBanner>}
      </aside>
      </div>

      {claim.pipeline_state === "done" && (
        <>
          <h2 className="mt-12 text-center text-sm font-semibold uppercase tracking-wide text-navy-soft">What the client sees</h2>
          <div className="relative isolate mt-2 overflow-hidden rounded-[2rem] px-4 pb-6 pt-12 ring-1 ring-line sm:px-6"><ClaimResult claim={claim} embedded /></div>
        </>
      )}

      <CitationDrawer claim={claim} id={open} onClose={() => setOpen(null)} />
    </div>
  );
}
