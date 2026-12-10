import {
  ArrowLeft, Check, Clock3, Copy, Download, FileText, Headset, ImageOff, Lightbulb, Network, Search, X,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, apiUrl } from "../api/client";
import type { ClaimDetail } from "../api/types";
import { AmountBreakdown, CheckRow, SourceCard } from "../design/claim";
import PageHero from "../design/PageHero";
import { EstimatePaper, PolicyDoc, ShieldSparkles } from "../design/illustrations";
import { Card, CardTitle, SecondaryButton, SidePanel, StatusBanner, TwoColumn, type Tone } from "../design/primitives";
import { amountOf, decisionRows, mainReason, type DecidedRow } from "../lib/decided";
import { eur, fmtDateTime, outcomeOf, type Outcome } from "../lib/format";
import CitationDrawer, { ClausesDrawer } from "./CitationDrawer";

const HERO: Record<Outcome, { pre: string; word: string; color: string; sub: string; tone: Tone; banner: string }> = {
  covered: { pre: "Your Claim is", word: "Covered", color: "text-ok", tone: "ok", banner: "Your claim is covered",
    sub: "We’ve reviewed your claim and it meets the terms of your policy." },
  not_covered: { pre: "Your Claim is", word: "Not Covered", color: "text-no", tone: "no", banner: "Your claim is not covered",
    sub: "We’ve reviewed your claim. Your policy does not cover this incident." },
  review: { pre: "Your Claim is", word: "In Review", color: "text-warn", tone: "warn", banner: "Our team will review your claim",
    sub: "A claims handler will look at your file and contact you. No decision has been made yet." },
  processing: { pre: "Your Claim is", word: "Processing", color: "text-royal", tone: "info", banner: "Your claim is being processed",
    sub: "Please wait a moment." },
};

function StatusIcon({ outcome }: { outcome: Outcome }) {
  const cls = "flex h-16 w-16 shrink-0 items-center justify-center rounded-full text-white shadow-lg sm:h-20 sm:w-20";
  if (outcome === "covered") return <span className={`${cls} bg-ok-icon shadow-green-600/25`} role="img" aria-label="Covered"><Check className="h-9 w-9 sm:h-11 sm:w-11" strokeWidth={3.2} /></span>;
  if (outcome === "not_covered") return <span className={`${cls} bg-no-icon`} role="img" aria-label="Not covered"><X className="h-9 w-9 sm:h-11 sm:w-11" strokeWidth={3.2} /></span>;
  return <span className={`${cls} bg-warn-icon`} role="img" aria-label="In review"><Clock3 className="h-9 w-9 sm:h-10 sm:w-10" strokeWidth={2.6} /></span>;
}

/** The id a source chip opens: a clause for the policy row, otherwise the first evidence that exists. */
function chipTarget(row: DecidedRow, claim: ClaimDetail): string | null {
  const ev = new Set(claim.evidence_store.evidences.map((e) => e.evidence_id));
  const clauses = row.openIds.filter((i) => i.startsWith("C-"));
  const evid = row.openIds.filter((i) => ev.has(i));
  return row.key === "policy" ? clauses[0] ?? evid[0] ?? null : evid[0] ?? clauses[0] ?? null;
}

function SupportDialog({ onClose }: { onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-navy/30 p-4" onClick={onClose}>
      <div className="card w-full max-w-sm bg-white p-6 text-center" role="dialog" aria-modal="true" aria-labelledby="support-title" onClick={(e) => e.stopPropagation()}>
        <Headset className="mx-auto h-10 w-10 text-royal" aria-hidden />
        <p id="support-title" className="mt-3 text-lg font-bold">Contact Support</p>
        <p className="mt-2 text-body text-navy-soft">This is a demo: no support desk is connected.</p>
        <button ref={close} className="btn-secondary mt-5" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}

export default function ClaimResult({ claim, embedded = false, footer }: { claim: ClaimDetail; embedded?: boolean; footer?: ReactNode }) {
  const [open, setOpen] = useState<string | null>(null);
  const [terms, setTerms] = useState(false);
  const [support, setSupport] = useState(false);
  const [copied, setCopied] = useState(false);
  const outcome = outcomeOf(claim);
  const h = HERO[outcome];
  const rows = decisionRows(claim);
  const amount = amountOf(claim);
  const ev = claim.evidence_store.evidences;

  // ---- "What we looked at": real files of this claim
  const photoEvs = ev.filter((e) => e.source_type === "image");
  const photoFile = claim.files.find((f) => f.kind === "image" && f.status === "ok" && photoEvs.some((e) => e.file_id === f.file_id))
    ?? claim.files.find((f) => f.kind === "image" && f.status === "ok");
  const photosOk = photoEvs.length > 0 && photoEvs.every((e) => e.status === "ok" && e.attributes.is_vehicle !== false);
  const estimateEv = ev.find((e) => e.evidence_id === "ev-pdf-estimate-amount");
  const estimateFile = estimateEv?.file_id ? claim.files.find((f) => f.file_id === estimateEv.file_id) : undefined;
  const coverage = ev.find((e) => e.evidence_id === "ev-policy-coverage");
  const validity = ev.find((e) => e.evidence_id === "ev-policy-validity");
  const policyOk = !!coverage && validity?.attributes.valid_on_incident_date !== false;
  const citationsOk = claim.status !== "citation_invalid" && !claim.evidence_store.errors.some((e) => e.code === "citation_invalid");
  const fileErrors = new Set(claim.evidence_store.errors.map((e) => e.file_id).filter(Boolean));

  const copyLetter = async () => {
    if (!claim.letter) return;
    await navigator.clipboard?.writeText(claim.letter.text);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  let amountProps: { amount: string; caption?: string; lines: { label: string; value: string; strong?: boolean }[]; note?: ReactNode };
  if (outcome === "covered" && amount.payout != null) {
    amountProps = {
      amount: eur(amount.payout),
      lines: [
        ...(amount.estimate != null ? [{ label: "Repair estimate", value: eur(amount.estimate) }] : []),
        ...(amount.deductible != null ? [{ label: "Deductible", value: `−${eur(amount.deductible)}` }] : []),
        { label: "Your payout", value: eur(amount.payout), strong: true },
      ],
    };
  } else if (outcome === "not_covered") {
    amountProps = { amount: eur(0), lines: [], note: "Nothing is paid, because your policy does not cover this incident. The clause is in Policy T&C." };
  } else {
    amountProps = { amount: "Not decided yet", lines: [], note: "The amount will be set once a claims handler has reviewed your file." };
  }

  return (
    <div>
      <PageHero
        badge={embedded ? undefined : (
          <Link to="/claims" className="inline-flex items-center gap-2.5 rounded-full bg-sky-chip/90 py-2 pl-4 pr-5 text-body font-medium text-navy shadow-sm ring-1 ring-white/70 hover:bg-sky-chip">
            <ArrowLeft className="h-5 w-5" aria-hidden /> Back to My Claims
          </Link>
        )}
        leading={<StatusIcon outcome={outcome} />}
        title={<>{h.pre} <span className={h.color}>{h.word}</span></>}
        subtitle={h.sub}
        wideText
      />

      <TwoColumn
        sideWidth="430px"
        main={
          <Card className="space-y-6 p-5 sm:p-7">
            <StatusBanner tone={h.tone} title={h.banner}>{mainReason(claim)}</StatusBanner>

            <AmountBreakdown
              {...amountProps}
              actions={<>
                {claim.letter && (
                  <a className="btn-secondary whitespace-nowrap" href={api.letterPdfUrl(claim.claim_id)} download>
                    <Download className="h-5 w-5 text-royal" aria-hidden /> Download PDF
                  </a>
                )}
                <SecondaryButton type="button" className="whitespace-nowrap" onClick={() => setTerms(true)} icon={<FileText className="h-5 w-5 text-royal" aria-hidden />}>
                  Policy T&amp;C
                </SecondaryButton>
              </>}
            />

            {rows.length > 0 && (
              <div>
                <CardTitle icon={<Network className="h-7 w-7 text-royal" aria-hidden />}>How we decided</CardTitle>
                <ol className="mt-3">
                  {rows.map((r, i) => {
                    const target = chipTarget(r, claim);
                    return (
                      <CheckRow
                        key={r.key}
                        index={i}
                        mark={r.mark}
                        question={r.question}
                        answer={r.answer}
                        chip={r.source || undefined}
                        onChip={target ? () => setOpen(target) : undefined}
                        last={i === rows.length - 1}
                      />
                    );
                  })}
                </ol>
              </div>
            )}
          </Card>
        }
        side={
          <SidePanel>
            <Card className="p-5">
              <CardTitle icon={<Search className="h-7 w-7 text-royal" strokeWidth={2.4} aria-hidden />}>What we looked at</CardTitle>
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-2">
                <SourceCard
                  label="Your photos"
                  ok={photoEvs.length === 0 ? null : photosOk && !(photoFile && fileErrors.has(photoFile.file_id))}
                  problem={photoEvs.length ? "A photo could not be fully used" : "No photo was sent"}
                  onOpen={photoEvs[0] ? () => setOpen(photoEvs[0].evidence_id) : undefined}
                  picture={photoFile
                    ? <img src={apiUrl(photoFile.url)} alt={`Your photo: ${photoFile.original_name}`} className="h-full w-full object-cover" loading="lazy" width={200} height={92} />
                    : <div className="flex h-full items-center justify-center"><ImageOff className="h-8 w-8 text-navy-soft" aria-label="No photo" /></div>}
                />
                <SourceCard
                  label="Your estimate"
                  ok={estimateEv ? estimateEv.status === "ok" : null}
                  problem={estimateEv ? "The estimate could not be fully read" : "No usable estimate"}
                  onOpen={estimateEv ? () => setOpen(estimateEv.evidence_id) : undefined}
                  picture={estimateFile?.kind === "image" && estimateFile.status === "ok"
                    ? <img src={apiUrl(estimateFile.url)} alt="Your repair estimate" className="h-full w-full object-cover" loading="lazy" width={200} height={92} />
                    : <EstimatePaper className="h-full w-full" />}
                />
                <SourceCard
                  label="Your policy"
                  ok={policyOk}
                  problem={coverage ? "Incident outside the policy period" : "Policy not found"}
                  onOpen={coverage ? () => setOpen(coverage.evidence_id) : undefined}
                  picture={<PolicyDoc className="h-full w-full" />}
                />
                <SourceCard
                  label="Verified sources"
                  ok={citationsOk}
                  problem="A reference could not be verified"
                  onOpen={() => setTerms(true)}
                  picture={<ShieldSparkles className="h-full w-full" />}
                />
              </div>
            </Card>
            <div className="card-tint p-5">
              <div className="flex items-start gap-4">
                <Lightbulb className="h-8 w-8 shrink-0 text-royal" aria-hidden />
                <div>
                  <p className="text-[17px] font-bold text-navy">Need help?</p>
                  <p className="mt-1 text-body text-navy-soft">If you have any questions about this decision, our team is here to help.</p>
                </div>
              </div>
              <div className="mt-4 flex justify-center">
                <SecondaryButton type="button" onClick={() => setSupport(true)} icon={<Headset className="h-5 w-5 text-royal" aria-hidden />}>Contact Support</SecondaryButton>
              </div>
            </div>
          </SidePanel>
        }
      />

      {footer && <div className="mt-8">{footer}</div>}

      {/* below the fold: the letter and the timeline */}
      <div className="mt-10 grid gap-6 lg:grid-cols-[minmax(0,1fr)_430px]">
        {claim.letter && (
          <Card className="p-6">
            <CardTitle icon={<FileText className="h-7 w-7 text-royal" aria-hidden />}>Your claim letter</CardTitle>
            <p className="mt-1 text-body text-navy-soft">A letter with the decision and the next steps.</p>
            <div className="mt-4 flex flex-wrap gap-3">
              <SecondaryButton type="button" onClick={copyLetter} icon={copied ? <Check className="h-5 w-5 text-ok-icon" aria-hidden /> : <Copy className="h-5 w-5 text-royal" aria-hidden />}>
                {copied ? "Copied" : "Copy text"}
              </SecondaryButton>
              <a className="btn-secondary" href={api.letterPdfUrl(claim.claim_id)} download><Download className="h-5 w-5 text-royal" aria-hidden /> Download PDF</a>
            </div>
            <details className="mt-4">
              <summary className="cursor-pointer text-sm font-semibold text-royal">Read the letter</summary>
              <pre className="mt-3 whitespace-pre-wrap rounded-2xl bg-sky-tint/70 p-4 font-sans text-sm leading-relaxed">{claim.letter.text}</pre>
            </details>
          </Card>
        )}
        <Card className="p-6">
          <CardTitle icon={<Clock3 className="h-7 w-7 text-royal" aria-hidden />}>Timeline</CardTitle>
          <ol className="mt-4 space-y-4">
            {claim.timeline.map((t, i) => (
              <li key={t.key + i} className="relative flex gap-3">
                {i < claim.timeline.length - 1 && <span className="absolute left-[11px] top-6 h-[calc(100%-0.25rem)] w-0.5 bg-royal/40" aria-hidden />}
                <span className={`relative z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${t.key === "decision_ready" || t.key === "reviewed" ? "bg-ok-icon text-white" : "border-2 border-royal bg-white"}`}>
                  {t.key === "decision_ready" || t.key === "reviewed" ? <Check className="h-4 w-4" strokeWidth={3} aria-hidden /> : <span className="h-2.5 w-2.5 rounded-full bg-royal" />}
                </span>
                <div><p className="font-semibold leading-tight">{t.label}</p><p className="text-sm text-navy-soft">{fmtDateTime(t.ts)}</p></div>
              </li>
            ))}
          </ol>
        </Card>
      </div>

      <CitationDrawer claim={claim} id={open} onClose={() => setOpen(null)} />
      <ClausesDrawer claim={claim} open={terms} onClose={() => setTerms(false)} />
      {support && <SupportDialog onClose={() => setSupport(false)} />}
    </div>
  );
}
