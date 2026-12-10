// Typed REST client. Base URL: VITE_API_URL (empty = same origin, /api proxied by Vite or nginx).
import type {
  ApiError, ClaimDetail, ClaimSummary, CreateClaimResponse, MetricsResponse, ReviewRequest, SampleInfo,
} from "./types";

export const API_BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export const apiUrl = (path: string) => (path.startsWith("http") || path.startsWith("/fixtures") ? path : `${API_BASE}${path}`);

export class ApiFailure extends Error {
  constructor(public status: number, public body: ApiError) {
    super(body.message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(apiUrl(path), { ...init, headers: { Accept: "application/json", ...(init?.headers ?? {}) } });
  } catch {
    throw new ApiFailure(0, { code: "network", message: "Cannot reach the server. Is the API running?", details: [] });
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    throw new ApiFailure(res.status, data?.code ? data : { code: "http_" + res.status, message: res.statusText, details: [] });
  }
  return data as T;
}

export const api = {
  listClaims: (q: { route?: string; status?: string; source?: string } = {}) => {
    const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
    return request<ClaimSummary[]>(`/api/claims${p.size ? `?${p}` : ""}`);
  },
  getClaim: (id: string) => request<ClaimDetail>(`/api/claims/${encodeURIComponent(id)}`),
  review: (id: string, body: ReviewRequest) =>
    request<ClaimDetail>(`/api/claims/${encodeURIComponent(id)}/review`, {
      method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" },
    }),
  samples: () => request<SampleInfo[]>("/api/samples"),
  runSample: (id: string) => request<CreateClaimResponse>(`/api/samples/${encodeURIComponent(id)}/run`, { method: "POST" }),
  reset: () => request<{ deleted: number }>("/api/demo/reset", { method: "POST" }),
  metrics: () => request<MetricsResponse>("/api/metrics"),
  evalResults: () => request<Record<string, unknown>>("/api/eval/results"),
  health: () => request<{ status: string; llm_mode: string; version: string }>("/api/health"),
  letterPdfUrl: (id: string) => apiUrl(`/api/claims/${encodeURIComponent(id)}/letter.pdf`),
  reportPdfUrl: (id: string) => apiUrl(`/api/claims/${encodeURIComponent(id)}/report.pdf`),
  eventsUrl: (id: string) => apiUrl(`/api/claims/${encodeURIComponent(id)}/events`),
};

export interface NewClaimFields {
  policy_id: string;
  incident_date: string;
  incident_type: string;
  description: string;
  claimed_amount_eur: string;
  language: "fr" | "en";
}

/** Multipart upload with progress (XHR: fetch has no upload progress). */
export function createClaim(fields: NewClaimFields, files: File[], onProgress: (pct: number) => void): Promise<CreateClaimResponse> {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    Object.entries(fields).forEach(([k, v]) => v !== "" && fd.append(k, v));
    files.forEach((f) => fd.append("files", f, f.name));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", apiUrl("/api/claims"));
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let body: unknown = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* non-JSON error page */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as CreateClaimResponse);
      else reject(new ApiFailure(xhr.status, (body as ApiError) ?? { code: "http_" + xhr.status, message: "Upload failed", details: [] }));
    };
    xhr.onerror = () => reject(new ApiFailure(0, { code: "network", message: "Upload failed: cannot reach the server.", details: [] }));
    xhr.send(fd);
  });
}
