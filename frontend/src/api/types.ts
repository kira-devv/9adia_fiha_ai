// Mirrors api/app/domain/*.py (Pydantic). Source of truth: docs/API_CONTRACT.md.
// Keep in sync by hand; field names are snake_case exactly as on the wire.

export type SourceType = "form" | "image" | "pdf" | "audio" | "contract" | "history" | "model";
export type ClaimStatus =
  | "ok"
  | "invalid_input"
  | "low_quality"
  | "extraction_failed"
  | "citation_invalid"
  | "needs_human_review";
export type ErrorCode =
  | "invalid_input"
  | "out_of_domain"
  | "low_quality"
  | "extraction_failed"
  | "citation_invalid"
  | "needs_human_review"
  | "llm_unavailable";
export type RiskLevel = "low" | "medium" | "high" | "unknown";
export type ConsistencyStatus = "consistent" | "ambiguous" | "inconsistent";
export type Stage =
  | "intake" | "form" | "policy" | "image" | "doc" | "history" | "rag"
  | "consistency" | "fraud" | "arbiter" | "validator" | "letter" | "orchestrator";

export type DecisionValue = "covered" | "not_covered" | "undetermined";
export type Route = "automatic" | "human_review" | "fraud_review";
export type IncidentType = "collision" | "mechanical_failure" | "theft" | "glass" | "other";
export type PipelineState = "queued" | "running" | "done";
export type StepName =
  | "reading_claim"
  | "analyzing_photos"
  | "checking_policy"
  | "verifying_consistency"
  | "preparing_result";
export type StepState = "pending" | "running" | "done" | "failed";
export type ReviewAction = "approve" | "override" | "request_info";

// ---------- EvidenceStore ----------
export interface Evidence {
  evidence_id: string; // ^ev-[a-z0-9-]+$
  source_type: SourceType;
  source_ref: string;
  claim: string;
  confidence: number; // 0..1
  attributes: Record<string, unknown>;
  agent: string;
  file_id: string | null;
  mock: boolean;
  status: "ok" | "low_quality" | "extraction_failed";
}

export interface FraudSignal {
  signal_id: string;
  weight: number;
  description: string;
  evidence_ids: string[];
}

export interface Fraud {
  score: number;
  signals: string[];
  risk_level: RiskLevel;
  signal_details: FraudSignal[];
  note: string;
  /** Tabular model trained on other data (Kaggle CC0): information unless FRAUD_TABULAR_IN_SCORE=true. */
  tabular?: { score: number; high: boolean; threshold_high: number; model: string; note: string; features: Record<string, string | number> } | null;
}

export interface Consistency {
  status: ConsistencyStatus;
  issues: string[];
}

export interface PipelineError {
  code: ErrorCode;
  stage: Stage;
  message: string;
  file_id: string | null;
  evidence_id: string | null;
}

export interface Rejection {
  stage: Stage;
  attempt: number;
  output: unknown;
  errors: string[];
  ts: string;
}

export interface EvidenceStore {
  claim_id: string;
  domain: "auto";
  evidences: Evidence[];
  fraud: Fraud;
  consistency: Consistency;
  status: ClaimStatus;
  errors: PipelineError[];
  rejections: Rejection[];
}

// ---------- Decision ----------
export interface Clause {
  clause_id: string; // ^C-\d{2}$
  title: string;
  text: string; // verbatim
  score: number;
  selected_by: "rule" | "rag" | "rule+rag";
}

export interface ReasonValue {
  field: string;
  value: unknown;
  evidence_id: string | null;
}

export interface Reason {
  code: string;
  text: string;
  citations: string[];
  values: ReasonValue[];
}

export interface Decision {
  decision: DecisionValue;
  route: Route;
  reasons: Reason[];
  citations: string[];
  confidence: number;
  eligible_amount_eur: number | null;
  needs_human_review: boolean;
  explanation: string;
  explanation_source: "llm" | "template";
  regenerations: number;
}

export interface Letter {
  language: "fr" | "en";
  text: string;
  paragraph_source: "llm" | "template";
}

// ---------- Claim ----------
export interface ClaimForm {
  policy_id: string;
  incident_date: string; // YYYY-MM-DD
  incident_type: IncidentType;
  description: string;
  claimed_amount_eur: number | null;
  declared_at: string | null;
  location: string | null;
  language: "fr" | "en";
}

export interface FileInfo {
  file_id: string;
  original_name: string;
  kind: "image" | "document";
  content_type: string;
  size_bytes: number;
  status: "ok" | "low_quality" | "invalid_input";
  message: string | null;
  url: string; // relative to VITE_API_URL, e.g. /api/claims/{id}/files/{file_id}
}

export interface StepStatus {
  step: StepName;
  state: StepState;
  message: string;
  ts: string | null;
}

export interface TimelineEntry {
  key: "submitted" | "analysis_completed" | "decision_ready" | "reviewed";
  label: string;
  ts: string;
}

export interface Review {
  action: ReviewAction;
  comment: string;
  reviewer: string;
  override_decision: DecisionValue | null;
  override_route: Route | null;
  ts: string;
}

export interface ClaimMetrics {
  latency_ms: number;
  cost_usd: number;
  llm_calls: number;
  regenerations: number;
  rag_recall_at_k: number | null;
  rag_k: number;
}

export interface ClaimDetail {
  claim_id: string;
  created_at: string;
  updated_at: string;
  source: "upload" | "sample";
  sample_id: string | null;
  pipeline_state: PipelineState;
  status: ClaimStatus;
  form: ClaimForm;
  files: FileInfo[];
  evidence_store: EvidenceStore;
  clauses: Clause[];
  decision: Decision | null;
  letter: Letter | null;
  steps: StepStatus[];
  timeline: TimelineEntry[];
  review: Review | null;
  metrics: ClaimMetrics;
  normalization_notes: string[];
}

export interface ClaimSummary {
  claim_id: string;
  created_at: string;
  source: "upload" | "sample";
  sample_id: string | null;
  policy_id: string;
  incident_type: IncidentType;
  incident_date: string;
  pipeline_state: PipelineState;
  status: ClaimStatus;
  decision: DecisionValue | null;
  route: Route | null;
  risk_level: RiskLevel | null;
  fraud_score: number | null;
  eligible_amount_eur: number | null;
  thumbnail_url: string | null;
  review_action: ReviewAction | null;
}

export interface CreateClaimResponse {
  claim_id: string;
  files: FileInfo[];
}

export interface ReviewRequest {
  action: ReviewAction;
  comment: string;
  reviewer: string;
  override_decision?: DecisionValue | null;
  override_route?: Route | null;
}

export interface SampleInfo {
  sample_id: string;
  title: string;
  description: string;
}

export interface ApiError {
  code: string; // invalid_input | file_too_large | rate_limited | not_found | validation_error
  message: string;
  details: { file: string | null; message: string }[];
}

// ---------- SSE ----------
export interface StepEvent { step: StepName; state: StepState; message: string; ts: string }
export interface EvidenceEvent { evidence: Evidence; ts: string }
export interface DecisionEvent {
  decision: DecisionValue;
  route: Route;
  risk_level: RiskLevel;
  fraud_score: number;
  eligible_amount_eur: number | null;
  confidence: number;
  ts: string;
}
export interface ErrorEvent { error: PipelineError; ts: string }
export interface DoneEvent {
  claim_id: string;
  status: ClaimStatus;
  decision: DecisionValue | null;
  route: Route | null;
  ts: string;
}

export type ClaimEvent =
  | { seq: number; type: "step"; data: StepEvent }
  | { seq: number; type: "evidence"; data: EvidenceEvent }
  | { seq: number; type: "decision"; data: DecisionEvent }
  | { seq: number; type: "error"; data: ErrorEvent }
  | { seq: number; type: "done"; data: DoneEvent };

// ---------- Metrics ----------
export interface AgentMetrics {
  calls: number;
  failures: number;
  failure_rate: number;
  p50_ms: number;
  p95_ms: number;
  cost_usd: number;
}

export interface MetricsResponse {
  agents: Record<string, AgentMetrics>;
  claims: { count: number; latency_p50_ms: number; latency_p95_ms: number; cost_mean_usd: number };
  regenerations: number;
  citation_invalid: number;
  rag: { recall_at_k_mean: number | null; claims: number; k: number };
}
