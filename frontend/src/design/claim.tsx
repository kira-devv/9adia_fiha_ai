// Claim-specific building blocks of the v2 result and processing pages.
import { AlertTriangle, Calculator, Check, X } from "lucide-react";
import type { ReactNode } from "react";

export type Mark = "yes" | "no" | "warn" | "final";

const MARK: Record<Mark, { cls: string; label: string; icon: ReactNode }> = {
  yes: { cls: "bg-ok-icon text-white", label: "Yes", icon: <Check className="h-4 w-4" strokeWidth={3.2} /> },
  no: { cls: "bg-no-icon text-white", label: "No", icon: <X className="h-4 w-4" strokeWidth={3.2} /> },
  warn: { cls: "bg-warn-icon text-white", label: "To be checked", icon: <AlertTriangle className="h-3.5 w-3.5" strokeWidth={2.8} /> },
  final: { cls: "bg-royal text-white", label: "Result", icon: <Check className="h-4 w-4" strokeWidth={3.2} /> },
};

export function MarkIcon({ mark, className = "" }: { mark: Mark; className?: string }) {
  const m = MARK[mark];
  return (
    <span className={`relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ring-4 ring-white ${m.cls} ${className}`} role="img" aria-label={m.label}>
      {m.icon}
    </span>
  );
}

/** One line of "How we decided": mark · question · plain answer · source chip (opens the evidence or clause). */
export function CheckRow({ mark, question, answer, chip, onChip, last = false, index = 0 }: {
  mark: Mark; question: string; answer: string; chip?: string; onChip?: () => void; last?: boolean; index?: number;
}) {
  const final = mark === "final";
  return (
    <li
      className={`relative grid grid-cols-[28px_minmax(0,1fr)] items-start gap-x-4 gap-y-1 py-3 motion-safe:animate-fade-up md:grid-cols-[28px_minmax(0,0.9fr)_minmax(0,1fr)_250px] md:items-center ${final ? "-mx-3 rounded-2xl bg-sky-chip/80 px-3" : "border-b border-line/70"}`}
      style={{ animationDelay: `${index * 90}ms` }}
    >
      {!last && <span className="absolute left-[13px] top-1/2 h-full w-0.5 bg-ok-icon/40" aria-hidden />}
      <MarkIcon mark={mark} />
      <p className={`text-body ${final ? "font-bold text-navy" : "text-navy"}`}>{question}</p>
      <p className={`col-start-2 text-body md:col-start-auto ${final ? "md:col-span-2 " : ""}${final ? "font-bold text-navy" : mark === "yes" ? "text-navy" : mark === "warn" ? "font-medium text-warn" : "font-medium text-no"}`}>{answer}</p>
      {!final && <div className="col-start-2 md:col-start-auto md:justify-self-end">
        {chip && onChip && <button type="button" className="chip-source whitespace-nowrap" onClick={onChip}>{chip}</button>}
      </div>}
    </li>
  );
}

export interface AmountLine { label: string; value: string; strong?: boolean }

/** "The amount, explained": big figure left, the computation right, actions at the far right. */
export function AmountBreakdown({ amount, caption, lines, actions, note }: {
  amount: string; caption?: string; lines: AmountLine[]; actions?: ReactNode; note?: ReactNode;
}) {
  return (
    <div className="grid gap-5 rounded-[var(--radius-card)] bg-sky-tint/80 p-5 ring-1 ring-line/60 sm:p-6 lg:grid-cols-[auto_minmax(0,1fr)_auto] lg:items-center">
      <div className="flex items-start gap-4 lg:border-r lg:border-line lg:pr-8">
        <Calculator className="h-10 w-10 shrink-0 text-royal" strokeWidth={1.6} aria-hidden />
        <div>
          <p className="whitespace-nowrap text-[17px] font-bold text-navy">The amount, explained</p>
          <p className={`mt-1 whitespace-nowrap font-extrabold leading-none tracking-tight text-navy ${/\d/.test(amount) ? "text-[2.75rem]" : "text-[1.75rem]"}`}>{amount}</p>
          {caption && <p className="mt-2 max-w-xs text-small text-navy-soft">{caption}</p>}
        </div>
      </div>
      <div>
        {lines.length > 0 ? (
          <dl className="space-y-1.5">
            {lines.map((l) => (
              <div key={l.label} className={`flex items-baseline justify-between gap-6 ${l.strong ? "mt-2 border-t border-line pt-2.5 font-bold" : ""}`}>
                <dt className={l.strong ? "text-[17px] text-navy" : "text-body text-navy-soft"}>{l.label}</dt>
                <dd className={`tabular-nums ${l.strong ? "text-[19px] text-navy" : "text-[17px] font-semibold text-navy"}`}>{l.value}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {note && <div className="text-body leading-relaxed text-navy-soft">{note}</div>}
      </div>
      {actions && <div className="flex flex-wrap gap-3 lg:flex-col">{actions}</div>}
    </div>
  );
}

/** "What we looked at": picture + ✓/⚠ + label; the whole card opens the matching evidence. */
/** ok = ✓, false = ⚠ (that source had a problem), null = nothing was provided (neutral, not a problem). */
export function SourceCard({ picture, label, ok, problem, onOpen }: {
  picture: ReactNode; label: string; ok: boolean | null; problem?: string; onOpen?: () => void;
}) {
  const body = (
    <>
      <div className="h-[92px] overflow-hidden bg-sky-tint">{picture}</div>
      <div className="flex items-center gap-2 px-3 py-2.5">
        {ok === null
          ? <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-200 text-xs font-bold text-no" role="img" aria-label="Not provided">–</span>
          : <MarkIcon mark={ok ? "yes" : "warn"} className="!h-5 !w-5 !ring-0 [&_svg]:h-3 [&_svg]:w-3" />}
        <span className="text-sm font-medium text-navy">{label}</span>
        {ok !== true && problem && <span className="sr-only">: {problem}</span>}
      </div>
    </>
  );
  const cls = "block w-full overflow-hidden rounded-2xl bg-white text-left ring-1 ring-line/80 transition hover:-translate-y-0.5 hover:shadow-md";
  return onOpen
    ? <button type="button" className={cls} onClick={onOpen} title={problem}>{body}</button>
    : <div className={cls} title={problem}>{body}</div>;
}

/** Live finding on the processing page: thumbnail · title · detail · source chip. */
export function FindingCard({ thumb, title, detail, chip, chipIcon, ok = true, onChip, index = 0 }: {
  thumb: ReactNode; title: string; detail: string; chip?: string; chipIcon?: ReactNode; ok?: boolean; onChip?: () => void; index?: number;
}) {
  return (
    <li className="flex items-center gap-4 overflow-hidden rounded-2xl bg-sky-tint/80 pr-4 ring-1 ring-line/50 motion-safe:animate-slide-in" style={{ animationDelay: `${index * 80}ms` }}>
      <div className="h-[84px] w-[92px] shrink-0 self-stretch overflow-hidden bg-sky-chip sm:h-[92px] sm:w-[148px]">{thumb}</div>
      <MarkIcon mark={ok ? "yes" : "warn"} className="!h-6 !w-6 !ring-0 [&_svg]:h-3.5 [&_svg]:w-3.5" />
      <div className="min-w-0 flex-1 py-3">
        <p className="text-[16px] font-bold leading-snug text-navy sm:truncate sm:text-[17px]">{title}</p>
        <p className="text-body text-navy-soft sm:truncate">{detail}</p>
      </div>
      {chip && (
        onChip
          ? <button type="button" className="chip-source hidden bg-white/80 sm:inline-flex" onClick={onChip}>{chipIcon}{chip}</button>
          : <span className="chip-source hidden bg-white/80 sm:inline-flex">{chipIcon}{chip}</span>
      )}
    </li>
  );
}
