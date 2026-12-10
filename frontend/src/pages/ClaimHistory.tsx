import { CheckCircle2, ChevronRight, Clock3, FilePlus2, ImageOff, Loader2, XCircle } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, apiUrl } from "../api/client";
import type { ClaimSummary } from "../api/types";
import { Empty, ErrorState, Loading } from "../components/ui";
import PageHero from "../design/PageHero";
import { INCIDENT_LABEL, OUTCOME_LABEL, eur, fmtDate, fmtDateTime, outcomeFromSummary, type Outcome } from "../lib/format";

const STATUS: Record<Outcome, { bar: string; pill: string; icon: ReactNode }> = {
  covered: { bar: "bg-ok-icon", pill: "bg-ok-tint text-ok ring-emerald-200", icon: <CheckCircle2 className="h-4 w-4" aria-hidden /> },
  not_covered: { bar: "bg-no-icon", pill: "bg-no-tint text-no ring-slate-200", icon: <XCircle className="h-4 w-4" aria-hidden /> },
  review: { bar: "bg-warn-icon", pill: "bg-warn-tint text-warn ring-amber-200", icon: <Clock3 className="h-4 w-4" aria-hidden /> },
  processing: { bar: "bg-royal", pill: "bg-sky-chip text-royal ring-line", icon: <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> },
};

/** The claim's first photo; a neutral tile when there is none or it can no longer be served. */
function Thumb({ url }: { url: string | null }) {
  const [broken, setBroken] = useState(false);
  if (!url || broken) {
    return <div className="flex h-full w-full items-center justify-center text-navy-soft"><ImageOff className="h-7 w-7" aria-label="No photo" /></div>;
  }
  return <img src={apiUrl(url)} alt="Your photo" className="h-full w-full object-cover" loading="lazy" onError={() => setBroken(true)} />;
}

export default function ClaimHistory() {
  const [rows, setRows] = useState<ClaimSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.listClaims().then((r) => { setRows(r); setError(null); }).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);
  useEffect(() => {
    if (!rows?.some((r) => r.pipeline_state !== "done")) return;
    const t = window.setInterval(load, 3000);
    return () => window.clearInterval(t);
  }, [rows, load]);

  return (
    <div>
      <PageHero
        title="My Claims"
        subtitle="Follow the status of your claims and open any of them to see how we decided."
      >
        <Link to="/claim/new" className="btn-primary mt-6"><FilePlus2 className="h-5 w-5" aria-hidden /> New claim</Link>
      </PageHero>

      {error ? <ErrorState message={error} onRetry={load} /> : !rows ? <Loading /> : rows.length === 0 ? (
        <Empty title="No claims yet">Start a claim, or try a demo claim from the Home page.</Empty>
      ) : (
        <ul className="grid gap-4 lg:grid-cols-2">
          {rows.map((r) => {
            const o = outcomeFromSummary(r.decision, r.route, r.pipeline_state === "done");
            const s = STATUS[o];
            const to = r.pipeline_state === "done" ? `/claim/${r.claim_id}` : `/claim/${r.claim_id}/processing`;
            const amount = o === "covered" ? eur(r.eligible_amount_eur) : o === "not_covered" ? eur(0) : o === "review" ? "Not decided yet" : "…";
            return (
              <li key={r.claim_id}>
                <Link to={to} className="card relative flex items-center gap-4 overflow-hidden p-4 pl-6 transition hover:-translate-y-0.5 hover:shadow-lg">
                  <span className={`absolute inset-y-0 left-0 w-1.5 ${s.bar}`} aria-hidden />
                  <div className="h-20 w-24 shrink-0 overflow-hidden rounded-xl bg-sky-tint ring-1 ring-line/60">
                    <Thumb url={r.thumbnail_url} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[17px] font-bold text-navy">#{r.claim_id}</p>
                    <p className="text-sm text-navy-soft">{INCIDENT_LABEL[r.incident_type]} · {fmtDate(r.incident_date)}</p>
                    <p className="text-xs text-navy-soft">Submitted {fmtDateTime(r.created_at)}{r.sample_id ? " · demo claim" : ""}</p>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ring-1 ${s.pill}`}>
                        {s.icon}{r.review_action ? "Reviewed" : OUTCOME_LABEL[o]}
                      </span>
                      <span className="text-sm font-semibold text-navy">{amount}</span>
                    </div>
                  </div>
                  <span className="btn-secondary hidden px-4 py-2 sm:inline-flex">View <ChevronRight className="h-4 w-4" aria-hidden /></span>
                  <ChevronRight className="h-5 w-5 text-navy-soft sm:hidden" aria-hidden />
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
