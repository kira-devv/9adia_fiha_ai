import { BarChart3, Loader2, Play, RefreshCw, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { ClaimSummary, MetricsResponse, SampleInfo } from "../api/types";
import { Empty, ErrorState, Loading, Pill } from "../components/ui";
import AgentHeader from "../design/AgentHeader";
import { DECISION_LABEL, INCIDENT_LABEL, RISK_LABEL, RISK_STYLE, ROUTE_LABEL, STATUS_LABEL, eur, fmtDateTime } from "../lib/format";

const TABS = [
  { key: "review", label: "Needs review", route: "human_review,fraud_review" },
  { key: "fraud", label: "Risk review", route: "fraud_review" },
  { key: "human", label: "Human review", route: "human_review" },
  { key: "auto", label: "Automatic", route: "automatic" },
  { key: "all", label: "All", route: "" },
] as const;

export default function AgentQueue() {
  const nav = useNavigate();
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("review");
  const [rows, setRows] = useState<ClaimSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [samples, setSamples] = useState<SampleInfo[]>([]);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [mode, setMode] = useState<string>("");
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    const t = TABS.find((x) => x.key === tab)!;
    api.listClaims({ route: t.route }).then((r) => { setRows(r); setError(null); }).catch((e) => setError(e.message));
    api.metrics().then(setMetrics).catch(() => {});
  }, [tab]);
  useEffect(() => { setRows(null); load(); }, [load]);
  useEffect(() => {
    api.samples().then(setSamples).catch(() => {});
    api.health().then((h) => setMode(h.llm_mode)).catch(() => {});
  }, []);

  const run = async (id: string) => {
    setBusy(id);
    try {
      const r = await api.runSample(id);
      nav(`/claim/${r.claim_id}/processing`);
    } finally { setBusy(null); }
  };
  const reset = async () => {
    if (!window.confirm("Delete all claims (demo reset)?")) return;
    setBusy("reset");
    await api.reset().catch(() => {});
    setBusy(null);
    load();
  };

  return (
    <div>
      <AgentHeader
        title="Review queue"
        subtitle="Claims routed to a human: risk indicators, missing evidence, low confidence or rejected outputs."
        actions={<>
          {mode && <Pill className={mode === "live" ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-amber-50 text-amber-800 ring-amber-200"}>LLM {mode}</Pill>}
          <Link to="/agent/eval" className="btn-secondary py-2"><BarChart3 className="h-4 w-4 text-royal" aria-hidden /> Evaluation</Link>
          <button className="btn-ghost" onClick={load} aria-label="Refresh"><RefreshCw className="h-4 w-4" aria-hidden /></button>
        </>}
      />

      {metrics && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {[
            ["Claims processed", String(metrics.claims.count)],
            ["Latency p50", `${(metrics.claims.latency_p50_ms / 1000).toFixed(1)} s`],
            ["Latency p95", `${(metrics.claims.latency_p95_ms / 1000).toFixed(1)} s`],
            ["Cost / claim", `$${metrics.claims.cost_mean_usd.toFixed(4)}`],
            ["Regenerations · rejected", `${metrics.regenerations} · ${metrics.citation_invalid}`],
            [`Clause recall@${metrics.rag?.k || 3} (mean)`, metrics.rag?.recall_at_k_mean == null ? "–" : `${Math.round(metrics.rag.recall_at_k_mean * 100)} %`],
          ].map(([k, v]) => (
            <div key={k} className="card px-4 py-3"><p className="text-xs text-navy-soft">{k}</p><p className="text-xl font-extrabold">{v}</p></div>
          ))}
        </div>
      )}

      <div className="card mt-6 p-4">
        <p className="text-sm font-semibold">Demo cases</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {samples.map((s) => (
            <button key={s.sample_id} className="btn-outline py-2 text-sm" onClick={() => run(s.sample_id)} disabled={!!busy} title={s.title}>
              {busy === s.sample_id ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} {s.sample_id}
            </button>
          ))}
          <button className="btn-ghost ml-auto text-sm text-rose-600 hover:bg-rose-50" onClick={reset} disabled={!!busy}>
            <RotateCcw className="h-4 w-4" /> Reset demo data
          </button>
        </div>
      </div>

      <div className="mt-6 flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            aria-pressed={tab === t.key}
            className={tab === t.key ? "chip bg-royal font-semibold text-white" : "chip-outline"}>
            {t.label}
          </button>
        ))}
      </div>

      <div className="mt-4">
        {error ? <ErrorState message={error} onRetry={load} /> : !rows ? <Loading /> : rows.length === 0 ? (
          <Empty title="Nothing in this queue">Run a demo case above to fill it.</Empty>
        ) : (
          <div className="card overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-navy-soft">
                <tr className="border-b border-blue-50">
                  {["Claim", "Submitted", "Type", "Decision", "Route", "Risk", "Status", "Amount", "Review"].map((h) => <th key={h} className="px-4 py-3">{h}</th>)}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.claim_id} className="cursor-pointer border-b border-blue-50 last:border-0 hover:bg-sky-tint/50" onClick={() => nav(`/agent/${r.claim_id}`)}>
                    <td className="px-4 py-3 font-semibold text-royal">{r.claim_id}{r.sample_id && <div className="text-xs font-normal text-navy-soft">{r.sample_id}</div>}</td>
                    <td className="px-4 py-3">{fmtDateTime(r.created_at)}</td>
                    <td className="px-4 py-3">{INCIDENT_LABEL[r.incident_type]}</td>
                    <td className="px-4 py-3">{r.decision ? DECISION_LABEL[r.decision] : "…"}</td>
                    <td className="px-4 py-3">{r.route ? ROUTE_LABEL[r.route] : "…"}</td>
                    <td className="px-4 py-3">{r.risk_level ? <Pill className={RISK_STYLE[r.risk_level]}>{RISK_LABEL[r.risk_level]} {r.risk_level !== "unknown" && r.fraud_score != null ? r.fraud_score.toFixed(2) : ""}</Pill> : "…"}</td>
                    <td className="px-4 py-3 text-xs">{r.pipeline_state === "done" ? STATUS_LABEL[r.status] : "Processing"}</td>
                    <td className="px-4 py-3">{eur(r.eligible_amount_eur)}</td>
                    <td className="px-4 py-3">{r.review_action ? <Pill className="bg-emerald-50 text-emerald-700 ring-emerald-200">{r.review_action}</Pill> : <span className="text-navy-soft">Pending</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
