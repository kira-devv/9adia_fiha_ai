import { useEffect, useState, type ReactNode } from "react";

import { ApiFailure, api } from "../api/client";
import { Empty, InfoBanner, Loading } from "../components/ui";
import AgentHeader from "../design/AgentHeader";

/* eslint-disable @typescript-eslint/no-explicit-any */
type R = any;

const pct = (x: number | null | undefined, d = 0) => (x == null ? "–" : `${(x * 100).toFixed(d)} %`);
const sec = (ms: number | null | undefined) => (ms == null ? "–" : `${(ms / 1000).toFixed(1)} s`);
const ROYAL = "#1d4ed8";

function Card({ title, children, note }: { title: string; children: ReactNode; note?: ReactNode }) {
  return (
    <section className="card p-6">
      <h2 className="text-lg font-bold">{title}</h2>
      {note && <p className="mt-1 text-sm text-navy-soft">{note}</p>}
      <div className="mt-4 overflow-x-auto">{children}</div>
    </section>
  );
}

function Table({ head, rows }: { head: ReactNode[]; rows: ReactNode[][] }) {
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="border-b border-blue-100 text-left text-xs uppercase tracking-wide text-navy-soft">
          {head.map((h, i) => <th key={i} className={`py-2 pr-4 font-semibold ${i ? "text-right" : ""}`}>{h}</th>)}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i} className="border-b border-blue-50 last:border-0">
            {r.map((c, j) => <td key={j} className={`py-2 pr-4 ${j ? "text-right tabular-nums" : ""}`}>{c}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Confusion matrix: counts in a single blue ramp (magnitude), the number always printed. */
function Confusion({ c, what }: { c: R; what: string }) {
  const max = Math.max(1, ...c.rows_expected_cols_got.flat());
  return (
    <table className="text-sm">
      <thead>
        <tr className="text-xs text-navy-soft">
          <th className="py-1 pr-3 text-left font-semibold">expected ↓ / got →</th>
          {c.labels.map((l: string) => <th key={l} className="px-2 py-1 font-semibold">{l}</th>)}
        </tr>
      </thead>
      <tbody>
        {c.labels.map((e: string, i: number) => (
          <tr key={e}>
            <th className="py-1 pr-3 text-left font-semibold">{e}</th>
            {c.rows_expected_cols_got[i].map((v: number, j: number) => (
              <td key={j} title={`${what}: expected ${e}, got ${c.labels[j]}: ${v}`}
                className={`h-10 w-24 text-center tabular-nums ring-2 ring-white ${i === j ? "font-bold" : ""}`}
                style={{ background: v ? `rgba(29,78,216,${0.08 + 0.6 * (v / max)})` : "#f8fafc", color: v / max > 0.6 ? "#fff" : undefined }}>
                {v}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Vertical bars from a baseline; one series, one hue; hover shows the exact value. */
function Histogram({ bins, counts, thresholds }: { bins: number[]; counts: number[]; thresholds: number[] }) {
  const W = 560, H = 200, pad = { l: 32, b: 28, t: 10, r: 8 };
  const max = Math.max(1, ...counts);
  const bw = (W - pad.l - pad.r) / counts.length;
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / max);
  const x = (s: number) => pad.l + s * (W - pad.l - pad.r);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-xl" role="img" aria-label="Fraud score histogram">
      {[0, Math.ceil(max / 2), max].map((t) => (
        <g key={t}><line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="#e2e8f0" />
          <text x={pad.l - 6} y={y(t) + 4} fontSize="11" textAnchor="end" fill="#3b4a7a">{t}</text></g>
      ))}
      {counts.map((c, i) => c > 0 && (
        <rect key={i} x={pad.l + i * bw + 1} y={y(c)} width={bw - 2} height={y(0) - y(c)} rx="2" fill={ROYAL}>
          <title>{`score ${bins[i].toFixed(1)}–${bins[i + 1].toFixed(1)}: ${c} claim(s)`}</title>
        </rect>
      ))}
      {thresholds.map((t) => (
        <g key={t}><line x1={x(t)} x2={x(t)} y1={pad.t} y2={y(0)} stroke="#0b1d5e" strokeDasharray="4 3" />
          <text x={x(t) + 4} y={pad.t + 10} fontSize="11" fill="#0b1d5e">{t}</text></g>
      ))}
      {[0, 0.2, 0.4, 0.6, 0.8, 1].map((t) => (
        <text key={t} x={x(t)} y={H - 8} fontSize="11" textAnchor="middle" fill="#3b4a7a">{t.toFixed(1)}</text>
      ))}
    </svg>
  );
}

/** Horizontal bars (one series): label, bar, value. */
function Bars({ items, unit = "" }: { items: { label: string; value: number }[]; unit?: string }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="max-w-xl space-y-1.5 text-sm">
      {items.map((it) => (
        <div key={it.label} className="flex items-center gap-3" title={`${it.label}: ${it.value}${unit}`}>
          <span className="w-28 shrink-0 text-navy-soft">{it.label}</span>
          <span className="h-3 rounded-r" style={{ width: `${Math.max(it.value ? 2 : 0, (it.value / max) * 70)}%`, background: ROYAL }} />
          <span className="tabular-nums">{it.value}{unit}</span>
        </div>
      ))}
    </div>
  );
}

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="card px-4 py-3">
      <p className="text-xs text-navy-soft">{label}</p>
      <p className="text-2xl font-extrabold tabular-nums">{value}</p>
      {sub && <p className="text-xs text-navy-soft">{sub}</p>}
    </div>
  );
}

/** Sections written by eval/vision_eval.py, eval/fraud_tabular.py, ...: {dashboard: {headline, tables, note}} */
function ExtraSection({ title, s }: { title: string; s: R }) {
  const d = s?.dashboard;
  if (!d) return null;
  return (
    <Card title={title} note={d.note}>
      {d.headline?.length > 0 && (
        <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {d.headline.map(([k, v]: [string, string]) => <Tile key={k} label={k} value={v} />)}
        </div>
      )}
      {d.tables?.map((t: R) => (
        <div key={t.title} className="mb-5 last:mb-0">
          <p className="mb-1 text-sm font-semibold">{t.title}</p>
          <Table head={t.head} rows={t.rows} />
        </div>
      ))}
    </Card>
  );
}

const judgeText = (j: R, k: string) =>
  j?.[k]?.win_rate == null ? "–" : `${pct(j[k].win_rate)} (95 % CI ${pct(j[k].ci95[0])}–${pct(j[k].ci95[1])})`;

/** Shows eval/results.json, written by `make eval` (eval/run_eval.py). Full protocol: eval/report.md. */
export default function AgentEval() {
  const [r, setR] = useState<R | null>(null);
  const [missing, setMissing] = useState<string | null>(null);

  useEffect(() => {
    api.evalResults().then(setR).catch((e) => setMissing(e instanceof ApiFailure ? e.body.message : String(e)));
  }, []);

  const head = <AgentHeader title="Evaluation" back={{ to: "/agent", label: "Review queue" }} />;
  if (missing) return <div>{head}<Empty title="No evaluation results yet">{missing}</Empty></div>;
  if (!r) return <div>{head}<Loading /></div>;

  const m = r.meta, h = r.headline, S = r.splits[m.headline_split];
  const judgePending = !r.judge && (r.judge_items?.length ?? 0) > 0;
  const f = S.fraud, st = S.stages, o = S.operations, pt = r.perturbations;
  return (
    <div className="space-y-6">
      <div>
        {head}
        <p className="-mt-2 max-w-4xl text-navy-soft">
          Synthetic bench, <b>{m.headline_split}</b> split ({h.n} cases of {m.n_cases}), <b>{m.mode}</b> mode, run on{" "}
          {m.date.slice(0, 10)} (commit <code className="font-mono">{m.git_commit}</code>). Full protocol and limits in{" "}
          <code className="font-mono">eval/report.md</code>. Refresh with <code className="font-mono">make eval</code>.
        </p>
      </div>
      {m.mode === "mock" && (
        <InfoBanner tone="warn">Mock mode: the stub reads the hints the generator wrote, so these numbers test the pipeline, not the models.</InfoBanner>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Decision accuracy" value={pct(h.decision_accuracy)} />
        <Tile label="Route accuracy" value={pct(h.route_accuracy)} />
        <Tile label="Invalid citations" value={pct(h.invalid_citation_rate, 1)} sub="target 0 %" />
        <Tile label="Fraud-review F1" value={h.fraud_f1 == null ? "–" : h.fraud_f1.toFixed(2)}
          sub={`only ${f.fraud_review.tp + f.fraud_review.fn} positive(s), all with 2 planted signals`} />
        <Tile label="Required clause recall" value={pct(h.required_clause_recall)} sub={`rule clauses in top-3: ${pct(h.rule_in_topk_recall_at_3)}`} />
        <Tile label="Latency p95 / claim" value={sec(h.latency_p95_ms)} sub={`p50 ${sec(h.latency_p50_ms)}`} />
        <Tile label="Cost / claim" value={`$${h.cost_mean_usd.toFixed(4)}`} sub={`run total $${m.total_llm_cost_usd}`} />
        <Tile label="Judge: ours more faithful"
          value={r.judge?.faithful?.win_rate != null ? pct(r.judge.faithful.win_rate) : judgePending ? "pending" : "–"}
          sub={r.judge ? `n=${r.judge.n}, vs template` : judgePending ? `${r.judge_items.length} decisions stored: make judge` : "not run"} />
      </div>

      <Card title="Routing: expected vs got" note={`Human-review recall ${pct(S.decision.human_routing.recall)}, precision ${pct(S.decision.human_routing.precision)}; abstention ${pct(S.decision.abstention_rate)}.`}>
        <Confusion c={S.decision.route_confusion} what="route" />
      </Card>

      <Card title="Fraud risk level: expected vs got" note={`fraud_review precision ${pct(f.fraud_review.precision)}, recall ${pct(f.fraud_review.recall)}. A risk level is a review trigger, never proof.`}>
        <Confusion c={f.risk_confusion} what="risk level" />
      </Card>

      <Card title="Fraud score distribution (claims per score bin)"
        note={`Dashed lines: thresholds medium ${f.thresholds.fraud_medium}, high ${f.thresholds.fraud_high}. ${f.score_histogram.unknown} claim(s) not assessed (missing estimate).`}>
        <Histogram bins={f.score_histogram.bins} counts={f.score_histogram.counts} thresholds={[f.thresholds.fraud_medium, f.thresholds.fraud_high]} />
      </Card>

      <Card title="Wrong answers by stage" note={`${st.wrong_cases} wrong decision or route, each attributed to the first stage whose output differs from the labels.`}>
        <Bars items={Object.entries(st.blamed_stage).map(([k, v]) => ({ label: k, value: v as number }))} />
      </Card>

      {pt?.n > 0 && (
        <Card title="Perturbations" note={`One per test case. Explained ${pct(pt.explained_rate)}, usable state ${pct(pt.usable_state_rate)}, routed correctly ${pct(pt.routed_correctly_rate)}.`}>
          <Table head={["Perturbation", "n", "Explained", "Usable state", "Routed correctly"]}
            rows={Object.entries(pt.per_kind).map(([k, v]: [string, R]) => [k, v.n, pct(v.explained), pct(v.usable), pct(v.routed_correctly)])} />
        </Card>
      )}

      {r.dev_vs_test && (
        <Card title="Dev vs test" note="A gap above 10 points would suggest over-tuning on dev.">
          <Table head={["Metric", "Dev", "Test", "Gap (pts)"]}
            rows={r.dev_vs_test.map((x: R) => [x.metric, pct(x.dev, 1), pct(x.test, 1), <span key="g" className={x.flag ? "font-bold text-amber-700" : ""}>{x.gap_points ?? "–"}{x.flag ? " ⚑" : ""}</span>])} />
        </Card>
      )}

      <Card title="Extraction" note={`Citations existing ${pct(S.extraction.citations_exist_rate, 1)}, supported (validator level 3) ${pct(S.extraction.citations_supported_rate, 1)}; schema errors ${S.extraction.schema_errors}; regenerations ${S.extraction.regenerations}.`}>
        <Table head={["Field", "Exact match", "n"]}
          rows={Object.entries(S.extraction.field_exact_match).map(([k, v]: [string, R]) => [k, pct(v.accuracy), v.n])} />
      </Card>

      <Card title="Operations per agent" note={`Per claim: latency mean ${sec(o.latency_mean_ms)}, p95 ${sec(o.latency_p95_ms)}; cost mean $${o.cost_mean_usd.toFixed(5)}, p95 $${o.cost_p95_usd.toFixed(5)}. Cache hits ${pct(o.cache_hit_rate)}, fallback answers ${pct(o.fallback_rate)}.`}>
        <Table head={["Agent", "Calls", "Cached", "Failures", "Fallback", "p50", "p95", "Cost"]}
          rows={Object.entries(o.per_agent).map(([k, v]: [string, R]) => [k, v.calls, v.cached, pct(v.failure_rate), pct(v.fallback_rate), sec(v.latency_p50_ms), sec(v.latency_p95_ms), `$${v.cost_usd.toFixed(5)}`])} />
      </Card>

      {(f.false_positives.length > 0 || f.false_negatives.length > 0) && (
        <Card title="Risk-level errors (examples)">
          <Table head={["Case", "Kind", "Expected", "Got", "Why"]}
            rows={[...f.false_positives.map((x: R) => ({ ...x, k: "higher" })), ...f.false_negatives.map((x: R) => ({ ...x, k: "lower" }))]
              .map((x: R) => [x.case_id, x.k, x.expected, x.got, <span key="w" className="block max-w-sm text-left text-xs">{x.why}</span>])} />
        </Card>
      )}

      {!r.judge && judgePending && (
        <Card title="LLM judge: pending" note="The judge needs another provider than the writer (gemini-3.5-flash-lite); its free-tier daily quota ran out on the day of the run.">
          <p className="text-sm text-slate-600">{r.judge_items.length} test decisions (our explanation and the template one, with their evidence) are stored in results.json. Run <code>make judge</code> once the quota is reset; the dashboard and the report update from the same file.</p>
        </Card>
      )}

      {r.judge && (
        <Card title="LLM judge: our explanation vs the template" note={`Judge ${r.judge.model} (another provider than the writer), ${r.judge.n} test decisions, random A/B order, ties count as half. It never changes a decision.`}>
          <Table head={["Criterion", "Ours wins"]} rows={[["More faithful to the evidence", judgeText(r.judge, "faithful")], ["Clearer", judgeText(r.judge, "clearer")]]} />
        </Card>
      )}

      <ExtraSection title="Vision on VehiDE photos" s={r.vision} />
      <ExtraSection title="Tabular fraud model (Kaggle, other population)" s={r.fraud_tabular} />
      <ExtraSection title="Orchestration latency" s={r.orchestration} />
      <ExtraSection title="Harder fraud cases (dev only, next to the thresholds)" s={r.fraud_hard} />
    </div>
  );
}
