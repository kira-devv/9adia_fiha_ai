// Plain-language findings for the processing page, built only from real pipeline output (SSE evidence events,
// the claim detail and the decision event). No fraud or risk wording ever reaches the client.
import type { ClaimDetail, DecisionEvent, Evidence, StepName } from "../api/types";
import { INCIDENT_LABEL, capitalize, eur, fmtDateL, outcomeFromSummary, OUTCOME_LABEL } from "./format";

export type FindingKind = "form" | "photo" | "estimate" | "policy" | "check" | "result";

export interface Finding {
  key: string;
  kind: FindingKind;
  title: string;
  detail: string;
  ok: boolean;
  chip: string;
  /** evidence or clause the chip opens */
  openId: string | null;
  /** served file to use as thumbnail (photo, or a photographed estimate) */
  fileUrl: string | null;
}

const attr = (e: Evidence | undefined, k: string) => (e ? e.attributes[k] : undefined);

export function findingsFor(step: StepName, ev: Evidence[], claim: ClaimDetail | null, decision: DecisionEvent | null): Finding[] {
  const lang = claim?.form.language ?? "en";
  const byId = (id: string) => ev.find((e) => e.evidence_id === id);
  const fileUrl = (e?: Evidence) => {
    const f = e?.file_id ? claim?.files.find((x) => x.file_id === e.file_id) : undefined;
    return f && f.kind === "image" && f.status === "ok" ? f.url : null;
  };
  const out: Finding[] = [];

  if (step === "reading_claim") {
    const t = byId("ev-form-incident-type"), d = byId("ev-form-incident-date"), a = byId("ev-form-claimed-amount");
    if (t || d) {
      out.push({
        key: "form", kind: "form", ok: true, chip: "Your form", openId: t?.evidence_id ?? d!.evidence_id, fileUrl: null,
        title: t ? INCIDENT_LABEL[attr(t, "incident_type") as keyof typeof INCIDENT_LABEL] ?? "Incident type read" : "Your claim form",
        detail: [d ? fmtDateL(String(attr(d, "incident_date")), lang) : null, a ? `${eur(Number(attr(a, "amount_eur")))} declared` : null].filter(Boolean).join(" · ") || "Form read",
      });
    }
  }

  if (step === "analyzing_photos") {
    ev.filter((e) => e.source_type === "image").forEach((e, i) => {
      const vehicle = attr(e, "is_vehicle") !== false;
      const damage = Boolean(attr(e, "damage"));
      const zone = attr(e, "zone") ? capitalize(String(attr(e, "zone"))) : "Your car";
      out.push({
        key: e.evidence_id, kind: "photo", chip: `Photo #${i + 1}`, openId: e.evidence_id, fileUrl: fileUrl(e),
        ok: vehicle && e.status === "ok",
        title: vehicle ? zone : "Photo not usable",
        detail: !vehicle ? "This photo does not seem to show a car"
          : e.status !== "ok" ? "Photo quality too low to read"
          : damage ? `${capitalize(String(attr(e, "severity") ?? "visible"))} damage` : "No visible damage",
      });
    });
    const amt = byId("ev-pdf-estimate-amount"), date = byId("ev-pdf-estimate-date");
    if (amt) {
      out.push({
        key: "estimate", kind: "estimate", chip: "Estimate", openId: amt.evidence_id, fileUrl: fileUrl(amt), ok: amt.status === "ok",
        title: "Repair estimate",
        detail: [eur(Number(attr(amt, "amount_eur"))), date ? fmtDateL(String(attr(date, "estimate_date")), lang) : null].filter(Boolean).join(" · "),
      });
    }
  }

  if (step === "checking_policy") {
    const cov = byId("ev-policy-coverage"), val = byId("ev-policy-validity"), ded = byId("ev-policy-deductible");
    if (cov) {
      const list = (attr(cov, "coverage") as string[] | undefined) ?? [];
      out.push({
        key: "coverage", kind: "policy", ok: true, chip: "Your policy", openId: cov.evidence_id, fileUrl: null,
        title: `Policy ${String(attr(cov, "policy_id") ?? claim?.form.policy_id ?? "")}`.trim(),
        detail: list.length ? `Covers: ${list.map((c) => c.replace(/_damage$/, "").replace(/_/g, " ")).join(", ")}` : "No coverage listed",
      });
    }
    if (val) {
      const inside = attr(val, "valid_on_incident_date") !== false;
      out.push({
        key: "validity", kind: "policy", ok: inside, chip: "Your policy", openId: val.evidence_id, fileUrl: null,
        title: inside ? "Policy active on the incident date" : "Incident date outside the policy period",
        detail: attr(val, "effective_from") ? `${fmtDateL(String(attr(val, "effective_from")), lang)} – ${fmtDateL(String(attr(val, "effective_to")), lang)}` : "Policy dates checked",
      });
    }
    if (ded) {
      out.push({
        key: "deductible", kind: "policy", ok: true, chip: "Your policy", openId: ded.evidence_id, fileUrl: null,
        title: "Deductible", detail: eur(Number(attr(ded, "deductible_eur"))),
      });
    }
  }

  if (step === "verifying_consistency" && claim) {
    const s = claim.evidence_store.consistency.status;
    const verified = claim.pipeline_state === "done" || claim.steps.some((x) => x.step === "verifying_consistency" && x.state === "done");
    if (verified) {
      out.push({
        key: "consistency", kind: "check", ok: s === "consistent", chip: "Cross-check", openId: null, fileUrl: null,
        title: s === "consistent" ? "Details match" : "Some details need checking",
        detail: s === "consistent" ? "Your photos, estimate and form agree" : "A claims handler will look at them",
      });
    }
  }

  if (step === "preparing_result" && decision) {
    const o = outcomeFromSummary(decision.decision, decision.route, true);
    out.push({
      key: "result", kind: "result", ok: true, chip: "Result", openId: null, fileUrl: null,
      title: "Your result is ready",
      detail: o === "covered" && decision.eligible_amount_eur != null ? `${OUTCOME_LABEL[o]} · ${eur(decision.eligible_amount_eur)}` : OUTCOME_LABEL[o],
    });
  }
  return out;
}
