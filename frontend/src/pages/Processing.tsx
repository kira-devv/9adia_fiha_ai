import {
  ArrowLeft, CalendarDays, Car as CarIcon, Check, CheckCircle2, ClipboardList, Clock3, Copy, Eye, FileCheck2, FileText,
  Image as ImageIcon, ListChecks, Loader2, ShieldCheck,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiUrl } from "../api/client";
import type { ClaimDetail, StepName } from "../api/types";
import { STEP_ORDER, useClaimEvents } from "../api/useClaimEvents";
import CitationDrawer from "../components/CitationDrawer";
import { FindingCard } from "../design/claim";
import PageHero, { HeroBadge } from "../design/PageHero";
import Stepper, { type StepVisual } from "../design/Stepper";
import { EstimatePaper, PolicyDoc, ShieldSparkles } from "../design/illustrations";
import { Card, CardTitle, IconTile, InfoBanner, SidePanel, TwoColumn } from "../design/primitives";
import { findingsFor, type Finding } from "../lib/findings";
import { INCIDENT_LABEL, clock, fmtDateL } from "../lib/format";

const STEP_TEXT: Record<StepName, { label: string; title: string; text: string; Icon: typeof FileText }> = {
  reading_claim: { label: "Reading Claim", title: "Reading Your Claim", text: "We’re reading the form and the files you sent.", Icon: ClipboardList },
  analyzing_photos: { label: "Analyzing Photos", title: "Analyzing Your Photos", text: "We’re reviewing the images and the estimate you provided to assess the damage.", Icon: ImageIcon },
  checking_policy: { label: "Checking Policy", title: "Checking Your Policy", text: "We’re checking what your policy covers and its dates.", Icon: ShieldCheck },
  verifying_consistency: { label: "Verifying Consistency", title: "Verifying Consistency", text: "We’re checking that your photos, estimate and form agree.", Icon: ListChecks },
  preparing_result: { label: "Preparing Result", title: "Preparing Your Result", text: "We’re writing your decision and your letter.", Icon: FileCheck2 },
};

function Thumb({ f }: { f: Finding }) {
  if (f.fileUrl) return <img src={apiUrl(f.fileUrl)} alt={f.kind === "photo" ? `Your photo: ${f.title}` : "Your repair estimate"} className="h-full w-full object-cover" loading="lazy" />;
  if (f.kind === "estimate") return <EstimatePaper className="h-full w-full" />;
  if (f.kind === "policy") return <PolicyDoc className="h-full w-full" />;
  if (f.kind === "check" || f.kind === "result") return <ShieldSparkles className="h-full w-full" />;
  return <div className="flex h-full w-full items-center justify-center"><ClipboardList className="h-9 w-9 text-royal" aria-hidden /></div>;
}

const CHIP_ICON: Record<string, ReactNode> = {
  photo: <ImageIcon className="h-4 w-4" aria-hidden />,
  estimate: <FileText className="h-4 w-4" aria-hidden />,
  policy: <ShieldCheck className="h-4 w-4" aria-hidden />,
  form: <ClipboardList className="h-4 w-4" aria-hidden />,
};

export default function Processing() {
  const { id } = useParams();
  const nav = useNavigate();
  const ev = useClaimEvents(id);
  const [claim, setClaim] = useState<ClaimDetail | null>(null);
  const [selected, setSelected] = useState<StepName | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [typicalUnderMinute, setTypicalUnderMinute] = useState(false);
  const [copied, setCopied] = useState(false);

  const doneCount = STEP_ORDER.filter((s) => ev.steps[s].state === "done" || ev.steps[s].state === "failed").length;
  const finished = !!ev.done;

  // the claim detail gives the form, the files (thumbnails) and, once checked, the consistency status
  useEffect(() => {
    if (!id) return;
    api.getClaim(id).then(setClaim).catch(() => {});
  }, [id, doneCount, finished]);
  useEffect(() => {
    api.metrics().then((m) => setTypicalUnderMinute(m.claims.count >= 3 && m.claims.latency_p95_ms > 0 && m.claims.latency_p95_ms < 60_000)).catch(() => {});
  }, []);
  useEffect(() => {
    if (finished) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [finished]);

  const running = STEP_ORDER.find((s) => ev.steps[s].state === "running");
  const current: StepName = running ?? (finished ? "preparing_result" : STEP_ORDER.find((s) => ev.steps[s].state === "pending") ?? "preparing_result");
  const shown = selected ?? current;
  const visual = (s: StepName): StepVisual => {
    const st = ev.steps[s].state;
    if (st === "failed") return "failed";
    if (s === current && !finished && st !== "done") return "active";
    return st === "done" ? "done" : "pending";
  };
  const findings = useMemo(() => findingsFor(shown, ev.evidence, claim, ev.decision), [shown, ev.evidence, claim, ev.decision]);
  const elapsed = claim ? (finished && claim.metrics.latency_ms ? claim.metrics.latency_ms : now - new Date(claim.created_at).getTime()) : null;
  const lang = claim?.form.language ?? "en";
  const st = STEP_TEXT[shown];
  const stepState = ev.steps[shown];

  const copyId = async () => {
    if (!id) return;
    await navigator.clipboard?.writeText(id);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div>
      <PageHero
        badge={
          <HeroBadge icon={finished ? <CheckCircle2 className="h-6 w-6 fill-ok-icon text-white" aria-hidden /> : <Loader2 className="h-6 w-6 animate-spin text-royal" aria-hidden />}>
            Claim #{id}
          </HeroBadge>
        }
        title={finished ? "Your Claim is Processed" : "Processing Your Claim…"}
        subtitle={finished
          ? "Your result is ready. Open it with View Details."
          : `We’re analysing your information.${typicalUnderMinute ? " This usually takes under a minute." : ""}`}
        overlay={elapsed != null && (
          <div className="absolute -bottom-3 right-0 flex items-center gap-3 rounded-2xl bg-white/85 px-4 py-3 shadow-[var(--shadow-card)] ring-1 ring-white backdrop-blur md:bottom-2 md:right-[-8px]" aria-live="off">
            <Clock3 className="h-8 w-8 text-royal" aria-hidden />
            <div className="leading-tight">
              <p className="text-[22px] font-bold tabular-nums text-navy">{clock(elapsed, finished)}</p>
              <p className="text-small text-navy-soft">{finished ? "total time" : "elapsed"}</p>
            </div>
          </div>
        )}
      />

      <TwoColumn
        sideWidth="340px"
        main={
          <Card className="p-5 sm:p-8">
            <Stepper
              steps={STEP_ORDER.map((s) => ({ key: s, label: STEP_TEXT[s].label, state: visual(s), running: ev.steps[s].state === "running" }))}
              selected={shown}
              onSelect={(k) => setSelected(k as StepName)}
            />

            <div className="mt-8 grid gap-6 md:grid-cols-[150px_minmax(0,1fr)]" aria-live="polite">
              <IconTile className="relative hidden h-[130px] w-[150px] md:flex">
                <st.Icon className="h-16 w-16" strokeWidth={1.5} aria-hidden />
                {stepState.state === "done" && (
                  <span className="absolute bottom-5 right-6 flex h-9 w-9 items-center justify-center rounded-full bg-royal text-white ring-4 ring-sky-chip"><Check className="h-5 w-5" strokeWidth={3} aria-hidden /></span>
                )}
              </IconTile>
              <div className="min-w-0">
                <h2 className="text-[24px] font-bold text-navy">{st.title}</h2>
                <p className="mt-1 text-[16px] text-navy-soft">
                  {stepState.state === "failed" ? "This step could not be completed; a claims handler will check it." : st.text}
                </p>
                {findings.length > 0 ? (
                  <ul className="mt-5 space-y-3">
                    {findings.map((f, i) => (
                      <FindingCard
                        key={f.key}
                        index={i}
                        thumb={<Thumb f={f} />}
                        title={f.title}
                        detail={f.detail}
                        ok={f.ok}
                        chip={f.chip}
                        chipIcon={CHIP_ICON[f.kind]}
                        onChip={f.openId && claim ? () => setOpen(f.openId) : undefined}
                      />
                    ))}
                  </ul>
                ) : (
                  <p className="mt-5 flex items-center gap-2 text-body text-navy-soft">
                    {stepState.state === "pending" ? "This step has not started yet." : stepState.state === "running"
                      ? <><Loader2 className="h-4 w-4 animate-spin text-royal" aria-hidden /> Working on it…</>
                      : "Nothing to show for this step."}
                  </p>
                )}
              </div>
            </div>

            <InfoBanner className="mt-7">
              {ev.mode === "polling"
                ? "Live updates are unavailable, so this page checks for progress every 3 seconds."
                : "This page updates live. You can leave it: your claim stays in My Claims."}
            </InfoBanner>
            {ev.connectionError && <InfoBanner tone="warn" className="mt-3">{ev.connectionError}</InfoBanner>}
          </Card>
        }
        side={
          <SidePanel>
            <Card className="p-6">
              <CardTitle icon={<FileText className="h-8 w-8 fill-royal/15 text-royal" aria-hidden />}>Claim Overview</CardTitle>
              <dl className="mt-5 space-y-4">
                <div>
                  <dt className="text-body text-navy-soft">Claim Number</dt>
                  <dd className="mt-0.5 flex items-center gap-2 text-[19px] font-bold text-navy">
                    <span className="break-all">#{id}</span>
                    <button type="button" className="btn-ghost p-1.5" onClick={copyId} aria-label={copied ? "Claim number copied" : "Copy claim number"}>
                      {copied ? <Check className="h-5 w-5 text-ok-icon" aria-hidden /> : <Copy className="h-5 w-5" aria-hidden />}
                    </button>
                  </dd>
                </div>
                <div className="flex gap-3">
                  <CalendarDays className="mt-0.5 h-6 w-6 shrink-0 text-royal" aria-hidden />
                  <div><dt className="text-body text-navy-soft">Incident Date</dt><dd className="font-bold text-navy">{claim ? fmtDateL(claim.form.incident_date, lang) : "…"}</dd></div>
                </div>
                <div className="flex gap-3">
                  <CarIcon className="mt-0.5 h-6 w-6 shrink-0 text-royal" aria-hidden />
                  <div><dt className="text-body text-navy-soft">Incident Type</dt><dd className="font-bold text-navy">{claim ? INCIDENT_LABEL[claim.form.incident_type] : "…"}</dd></div>
                </div>
              </dl>
              <div className="mt-6 rounded-2xl bg-sky-tint/90 px-4 pb-5 pt-2 text-center ring-1 ring-line/50">
                <ShieldSparkles className="mx-auto h-24 w-40" />
                <p className="font-bold text-navy">Your claim is in good hands</p>
                <p className="mt-1 text-sm text-navy-soft">Our AI and experts are working to give you the right decision.</p>
              </div>
            </Card>
          </SidePanel>
        }
      />

      <div className="mt-6 flex items-center justify-between gap-4">
        <Link to="/claim/new" className="btn-ghost whitespace-nowrap text-[17px]"><ArrowLeft className="h-5 w-5" aria-hidden /> Back to Home</Link>
        <span title={finished ? undefined : "Available when the analysis is finished"}>
          <button
            type="button"
            className={`whitespace-nowrap ${finished ? "btn-primary" : "btn-secondary px-6 py-3"}`}
            disabled={!finished}
            aria-describedby={finished ? undefined : "view-details-hint"}
            onClick={() => nav(`/claim/${id}`)}
          >
            <Eye className="h-5 w-5" aria-hidden /> View Details
          </button>
          {!finished && <span id="view-details-hint" className="sr-only">Available when the analysis is finished</span>}
        </span>
      </div>

      {claim && <CitationDrawer claim={claim} id={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
