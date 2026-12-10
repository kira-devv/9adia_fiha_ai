import { Check, Loader2, X } from "lucide-react";

export type StepVisual = "done" | "active" | "pending" | "failed";
export interface StepItem { key: string; label: string; state: StepVisual; running?: boolean }

const STATE_WORD: Record<StepVisual, string> = { done: "done", active: "current step", pending: "not started", failed: "problem" };

function Bubble({ n, state, running }: { n: number; state: StepVisual; running?: boolean }) {
  const base = "relative z-10 flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-lg font-bold transition";
  if (state === "done") return <span className={`${base} bg-royal text-white shadow-md shadow-blue-600/25`}><Check className="h-5 w-5" strokeWidth={3} aria-hidden /></span>;
  if (state === "failed") return <span className={`${base} bg-amber-500 text-white`}><X className="h-5 w-5" strokeWidth={3} aria-hidden /></span>;
  if (state === "active") return (
    <span className={`${base} bg-royal text-white shadow-md shadow-blue-600/30`}>
      {running ? <Loader2 className="absolute -inset-1 h-[52px] w-[52px] animate-spin text-royal/35" strokeWidth={1.5} aria-hidden /> : null}
      {n}
    </span>
  );
  return <span className={`${base} border-2 border-line bg-white text-muted`}>{n}</span>;
}

/**
 * Numbered stepper. Horizontal from sm up (labels under the circles, the active one underlined);
 * vertical list on phones. Steps that are done can be selected when onSelect is given.
 */
export default function Stepper({ steps, selected, onSelect, inline = false }: {
  steps: StepItem[];
  selected?: string;
  onSelect?: (key: string) => void;
  /** inline = label beside the circle (page 1: "1 Your Documents —— 2 What Happened"). */
  inline?: boolean;
}) {
  return (
    <ol className={`flex flex-col gap-3 sm:flex-row sm:items-start sm:gap-0 ${inline ? "sm:items-center" : ""}`} aria-label="Progress">
      {steps.map((s, i) => {
        const last = i === steps.length - 1;
        const clickable = !!onSelect && (s.state === "done" || s.state === "active" || s.state === "failed");
        const isSel = selected === s.key;
        const labelCls = s.state === "pending" ? "text-muted font-medium" : s.state === "active" || isSel ? "font-bold text-navy" : "font-medium text-navy";
        const inner = (
          <>
            <Bubble n={i + 1} state={s.state} running={s.running} />
            <span className={`text-[16px] ${labelCls} ${inline ? (s.state === "active" ? "!text-royal" : "") : "sm:mt-3 sm:text-center"}`}>
              {s.label}
              <span className="sr-only"> ({STATE_WORD[s.state]})</span>
            </span>
            {!inline && isSel && <span className="hidden h-[3px] w-[70%] rounded-full bg-royal sm:mt-2 sm:block" aria-hidden />}
          </>
        );
        const itemCls = `flex items-center gap-3 ${inline ? "" : "sm:flex-col sm:gap-0"} ${clickable ? "cursor-pointer rounded-xl" : ""}`;
        return (
          <li key={s.key} className={`relative flex ${inline && last ? "" : "sm:flex-1"} ${inline ? "items-center" : "sm:justify-center"}`} aria-current={s.state === "active" ? "step" : undefined}>
            {clickable ? (
              <button type="button" className={`${itemCls} text-left`} onClick={() => onSelect!(s.key)} aria-pressed={isSel}>{inner}</button>
            ) : (
              <div className={itemCls}>{inner}</div>
            )}
            {!last && (
              inline
                ? <span className="mx-5 hidden h-0.5 min-w-10 flex-1 rounded bg-line sm:block" aria-hidden />
                : <span className={`absolute left-[calc(50%+34px)] right-[calc(-50%+34px)] top-[22px] hidden h-0.5 rounded sm:block ${s.state === "done" ? "bg-royal/50" : "bg-line"}`} aria-hidden />
            )}
          </li>
        );
      })}
    </ol>
  );
}
