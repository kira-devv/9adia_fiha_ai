// "How we decided" rows, the banner reason and the amount, for the client result page.
// Mirrors backend/app/report.py (decision_rows, main_reason, amount_lines), which renders the same rows into
// the full report PDF and is covered by backend/tests/test_report.py. Keep both in step.
import type { ClaimDetail } from "../api/types";
import type { Mark } from "../design/claim";
import { INCIDENT_LABEL, outcomeOf, type Outcome } from "./format";

export interface DecidedRow {
  key: "car" | "policy" | "docs" | "agree" | "result";
  question: string;
  mark: Mark;
  answer: string;
  source: string;
  openIds: string[];
}

const NO_CODES: Record<string, string> = {
  exclusion_mechanical: "No, mechanical failure without a collision is excluded.",
  coverage_missing: "No, your policy does not include collision damage cover.",
  outside_policy_period: "No, the incident date is outside your policy period.",
};
const WARN_POLICY: Record<string, string> = {
  policy_missing: "We could not find your policy.",
  no_clause_for_type: "Your policy has no rule for this type of incident.",
};

export function decisionRows(c: ClaimDetail): DecidedRow[] {
  const d = c.decision;
  const out = outcomeOf(c);
  if (!d || out === "processing") return [];
  const by = new Map(d.reasons.map((r) => [r.code, r]));
  const cites = (code: string) => by.get(code)?.citations ?? [];
  const rows: DecidedRow[] = [];
  const final = () => [...rows, {
    key: "result" as const, question: "Result", mark: "final" as const, source: "", openIds: [],
    answer: out === "covered" ? "Your claim is covered." : out === "not_covered" ? "Your claim is not covered." : "Our team will review your claim.",
  }];

  const form = ["ev-form-incident-type", "ev-form-description"];
  if (by.has("out_of_domain")) {
    rows.push({ key: "car", question: "Is it a car claim?", mark: "warn", answer: "We could not confirm that it concerns a car.", source: "From your form", openIds: form });
    return final();
  }
  rows.push({ key: "car", question: "Is it a car claim?", mark: "yes", answer: "Yes, this is a car claim.", source: "From your form", openIds: form });

  const policy = `Your policy ${c.form.policy_id}`;
  for (const [code, text] of Object.entries(WARN_POLICY)) {
    if (by.has(code)) { rows.push({ key: "policy", question: "Your policy covers this?", mark: "warn", answer: text, source: policy, openIds: cites(code) }); return final(); }
  }
  for (const [code, text] of Object.entries(NO_CODES)) {
    if (by.has(code)) { rows.push({ key: "policy", question: "Your policy covers this?", mark: "no", answer: text, source: policy, openIds: cites(code) }); return final(); }
  }
  const kind = c.form.incident_type === "collision" ? "collision damage" : INCIDENT_LABEL[c.form.incident_type].toLowerCase();
  rows.push({ key: "policy", question: "Your policy covers this?", mark: "yes", answer: `Yes, ${kind} is covered.`, source: policy, openIds: cites("coverage_active").length ? cites("coverage_active") : ["ev-policy-coverage"] });

  const photos = c.evidence_store.evidences.filter((e) => e.source_type === "image");
  const files = ["ev-pdf-estimate-amount", ...photos.map((e) => e.evidence_id)];
  if (by.has("missing_evidence")) {
    const answer = "Not yet: no usable repair estimate was provided." + (by.has("damage_not_visible") ? " The photos show no visible damage." : "");
    rows.push({ key: "docs", question: "Do we have the needed documents?", mark: "warn", answer, source: "Your files", openIds: cites("missing_evidence") });
    return final();
  }
  if (by.has("extraction_issue")) {
    rows.push({ key: "docs", question: "Do we have the needed documents?", mark: "warn", answer: "Some documents could not be fully read; a claims handler will confirm them.", source: "Your files", openIds: files });
  } else {
    rows.push({ key: "docs", question: "Do we have the needed documents?", mark: "yes", answer: photos.length ? "Yes, photos and estimate are valid." : "Yes, the repair estimate is valid.", source: "Your files", openIds: files });
  }

  if (by.has("material_contradictions")) {
    rows.push({ key: "agree", question: "Do the documents agree?", mark: "warn", answer: "Some details don't match and need checking.", source: "Cross-check", openIds: cites("material_contradictions") });
    return final();
  }
  if (by.has("consistency_review")) {
    rows.push({ key: "agree", question: "Do the documents agree?", mark: "warn", answer: "The photos don't clearly confirm the damage.", source: "Cross-check", openIds: cites("consistency_review") });
    return final();
  }
  rows.push({ key: "agree", question: "Do the documents agree?", mark: "yes", answer: "Yes, details match.", source: "Cross-check", openIds: cites("damage_consistent").length ? cites("damage_consistent") : files });
  return final();
}

export function mainReason(c: ClaimDetail): string {
  const rows = decisionRows(c);
  const d = c.decision;
  if (!rows.length || !d) return "";
  if (outcomeOf(c) === "covered") return d.reasons.find((r) => r.code === "coverage_active")?.text ?? "Your claim meets the terms of your policy.";
  return rows.find((r) => r.mark === "no" || r.mark === "warn")?.answer ?? "A claims handler will confirm this decision.";
}

export interface Amount { outcome: Outcome; estimate: number | null; deductible: number | null; payout: number | null }

/** Values of the arbiter's deductible_applied reason; payout = decision.eligible_amount_eur. */
export function amountOf(c: ClaimDetail): Amount {
  const outcome = outcomeOf(c);
  const d = c.decision;
  const vals = Object.fromEntries((d?.reasons.find((r) => r.code === "deductible_applied")?.values ?? []).map((v) => [v.field, Number(v.value)]));
  return {
    outcome,
    estimate: outcome === "covered" && "amount_eur" in vals ? vals.amount_eur : null,
    deductible: outcome === "covered" && "deductible_eur" in vals ? vals.deductible_eur : null,
    payout: outcome === "covered" ? d?.eligible_amount_eur ?? null : outcome === "not_covered" ? 0 : null,
  };
}
