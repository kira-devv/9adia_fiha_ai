import type { ClaimDetail, ClaimStatus, DecisionValue, IncidentType, RiskLevel, Route } from "../api/types";

export const eur = (n: number | null | undefined) =>
  n === null || n === undefined ? "—" : new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(n);

export const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(iso.length === 10 ? iso + "T00:00:00" : iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";

export const fmtDateTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";

export const INCIDENT_LABEL: Record<IncidentType, string> = {
  collision: "Car accident (collision)",
  mechanical_failure: "Mechanical failure",
  theft: "Theft",
  glass: "Broken glass",
  other: "Other",
};

/** Client-facing outcome. Derived from route + decision, never from status alone (docs/API_CONTRACT.md). */
export type Outcome = "covered" | "not_covered" | "review" | "processing";

export function outcomeOf(c: Pick<ClaimDetail, "pipeline_state" | "decision">): Outcome {
  if (c.pipeline_state !== "done" || !c.decision) return "processing";
  if (c.decision.route !== "automatic") return "review";
  return c.decision.decision === "covered" ? "covered" : c.decision.decision === "not_covered" ? "not_covered" : "review";
}

export function outcomeFromSummary(decision: DecisionValue | null, route: Route | null, pipelineDone: boolean): Outcome {
  if (!pipelineDone || !decision || !route) return "processing";
  if (route !== "automatic") return "review";
  return decision === "covered" ? "covered" : decision === "not_covered" ? "not_covered" : "review";
}

export const OUTCOME_LABEL: Record<Outcome, string> = {
  covered: "Covered",
  not_covered: "Not covered",
  review: "Needs a review",
  processing: "Processing",
};

// ---- agent-facing labels (the agent may see technical states; still no accusation)
export const ROUTE_LABEL: Record<Route, string> = {
  automatic: "Automatic",
  human_review: "Human review",
  fraud_review: "Risk review",
};

export const RISK_LABEL: Record<RiskLevel, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  unknown: "Not assessed",
};

export const RISK_STYLE: Record<RiskLevel, string> = {
  low: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  medium: "bg-amber-50 text-amber-800 ring-amber-200",
  high: "bg-rose-50 text-rose-700 ring-rose-200",
  unknown: "bg-slate-100 text-slate-600 ring-slate-200",
};

export const STATUS_LABEL: Record<ClaimStatus, string> = {
  ok: "OK",
  invalid_input: "Incomplete / invalid input",
  low_quality: "Low-quality file",
  extraction_failed: "Extraction failed",
  citation_invalid: "Citation rejected",
  needs_human_review: "Needs human review",
};

export const DECISION_LABEL: Record<DecisionValue, string> = {
  covered: "Covered",
  not_covered: "Not covered",
  undetermined: "Undetermined",
};

/** Date in the claim's language: "17 Nov 2026" (en) / "17 nov. 2026" (fr). */
export const fmtDateL = (iso: string | null | undefined, lang: "en" | "fr" = "en") =>
  iso ? new Date(iso.length === 10 ? iso + "T00:00:00" : iso).toLocaleDateString(lang === "fr" ? "fr-FR" : "en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";

export const capitalize = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

/** Elapsed time: "0.8 s" / "42 s" under a minute (decimals when precise), "1:15 min" above. */
export const clock = (ms: number, precise = false) => {
  const s = Math.max(0, ms / 1000);
  if (s < 60) return precise && s < 10 ? `${s.toFixed(1)} s` : `${Math.floor(s)} s`;
  return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")} min`;
};
