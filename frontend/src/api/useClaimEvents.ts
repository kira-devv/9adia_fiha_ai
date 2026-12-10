// SSE hook: EventSource with replay (server sends history first), auto-reconnect with Last-Event-ID
// (native EventSource behaviour), and a polling fallback (GET /api/claims/{id} every 3 s) if SSE keeps failing.
import { useEffect, useRef, useState } from "react";
import { api } from "./client";
import type { ClaimDetail, DecisionEvent, DoneEvent, ErrorEvent, Evidence, StepName, StepState } from "./types";

export const STEP_ORDER: StepName[] = [
  "reading_claim", "analyzing_photos", "checking_policy", "verifying_consistency", "preparing_result",
];

export interface StepView { state: StepState; message: string; ts: string | null }

export interface ClaimEventsState {
  steps: Record<StepName, StepView>;
  evidence: Evidence[];
  errors: ErrorEvent[];
  decision: DecisionEvent | null;
  done: DoneEvent | null;
  mode: "connecting" | "sse" | "polling";
  connectionError: string | null;
}

const emptySteps = () =>
  Object.fromEntries(STEP_ORDER.map((s) => [s, { state: "pending", message: "", ts: null }])) as Record<StepName, StepView>;

function fromDetail(d: ClaimDetail, prev: ClaimEventsState): ClaimEventsState {
  const steps = emptySteps();
  d.steps.forEach((s) => (steps[s.step] = { state: s.state, message: s.message, ts: s.ts }));
  const done = d.pipeline_state === "done"
    ? { claim_id: d.claim_id, status: d.status, decision: d.decision?.decision ?? null, route: d.decision?.route ?? null, ts: d.updated_at }
    : null;
  return { ...prev, steps, evidence: d.evidence_store.evidences, done };
}

export function useClaimEvents(claimId: string | undefined): ClaimEventsState {
  const [state, setState] = useState<ClaimEventsState>({
    steps: emptySteps(), evidence: [], errors: [], decision: null, done: null, mode: "connecting", connectionError: null,
  });
  const failures = useRef(0);

  useEffect(() => {
    if (!claimId) return;
    let es: EventSource | null = null;
    let poll: number | null = null;
    let closed = false;

    const startPolling = () => {
      if (poll !== null || closed) return;
      setState((s) => ({ ...s, mode: "polling" }));
      const tick = async () => {
        try {
          const d = await api.getClaim(claimId);
          setState((s) => fromDetail(d, s));
          if (d.pipeline_state === "done" && poll !== null) window.clearInterval(poll);
        } catch (e) {
          setState((s) => ({ ...s, connectionError: (e as Error).message }));
        }
      };
      tick();
      poll = window.setInterval(tick, 3000);
    };

    // note: the server's `error` event shares its name with EventSource's own connection-error event;
    // only MessageEvents with data are pipeline events
    const on = <T,>(name: string, fn: (data: T) => void) =>
      es!.addEventListener(name, (ev) => {
        const data = (ev as MessageEvent).data;
        if (typeof data === "string" && data) fn(JSON.parse(data) as T);
      });

    try {
      es = new EventSource(api.eventsUrl(claimId));
    } catch {
      startPolling();
      return;
    }
    es.onopen = () => {
      failures.current = 0;
      setState((s) => ({ ...s, mode: "sse", connectionError: null }));
    };
    es.onerror = (ev) => {
      if (closed || (ev instanceof MessageEvent && ev.data)) return; // a pipeline `error` event, not a drop
      failures.current += 1; // EventSource reconnects by itself (sends Last-Event-ID)
      if (failures.current >= 3) {
        es?.close();
        startPolling();
      }
    };
    on<{ step: StepName; state: StepState; message: string; ts: string }>("step", (d) =>
      setState((s) => ({ ...s, steps: { ...s.steps, [d.step]: { state: d.state, message: d.message, ts: d.ts } } })));
    on<{ evidence: Evidence }>("evidence", (d) =>
      setState((s) => (s.evidence.some((e) => e.evidence_id === d.evidence.evidence_id) ? s : { ...s, evidence: [...s.evidence, d.evidence] })));
    on<ErrorEvent>("error", (d) => setState((s) => ({ ...s, errors: [...s.errors, d] })));
    on<DecisionEvent>("decision", (d) => setState((s) => ({ ...s, decision: d })));
    on<DoneEvent>("done", (d) => {
      setState((s) => ({ ...s, done: d }));
      closed = true;
      es?.close(); // server ends the stream after `done`; do not reconnect
    });

    return () => {
      closed = true;
      es?.close();
      if (poll !== null) window.clearInterval(poll);
    };
  }, [claimId]);

  return state;
}
