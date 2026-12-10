import { BookOpen, FileSearch, X } from "lucide-react";
import { useEffect } from "react";
import { apiUrl } from "../api/client";
import type { ClaimDetail } from "../api/types";

const SOURCE_LABEL: Record<string, string> = {
  form: "Claim form", image: "Photo", pdf: "Repair estimate", audio: "Audio", contract: "Policy", history: "Claim history", model: "Risk model",
};

export function CitationChip({ id, onOpen, small = false }: { id: string; onOpen: (id: string) => void; small?: boolean }) {
  const clause = id.startsWith("C-");
  return (
    <button
      onClick={() => onOpen(id)}
      className={`inline-flex items-center rounded-full font-semibold ring-1 transition hover:-translate-y-px hover:shadow ${small ? "mx-0.5 px-2 py-0 text-xs" : "px-4 py-1.5 text-sm"} ${clause ? "bg-white text-royal ring-royal/40" : "bg-sky-tint text-royal ring-blue-200"}`}
      title={clause ? "Open contract clause" : "Open evidence"}
    >
      {id}
    </button>
  );
}

function useEscape(onClose: () => void) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
}

/** "Policy T&C": every clause the decision cites, verbatim from the VeriClaim Mutual contract. */
export function ClausesDrawer({ claim, open, onClose }: { claim: ClaimDetail; open: boolean; onClose: () => void }) {
  useEscape(onClose);
  if (!open) return null;
  const cited = new Set(claim.decision?.citations ?? []);
  const clauses = claim.clauses.filter((c) => cited.has(c.clause_id));
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-navy/30" onClick={onClose}>
      <aside className="h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-2xl" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="Policy terms cited in this decision">
        <div className="flex items-start justify-between">
          <div className="flex items-center gap-3">
            <BookOpen className="h-6 w-6 text-royal" aria-hidden />
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-navy-soft">VeriClaim Mutual · Policy {claim.form.policy_id}</p>
              <p className="text-lg font-bold">Terms cited in this decision</p>
            </div>
          </div>
          <button className="btn-ghost" onClick={onClose} aria-label="Close" autoFocus><X className="h-5 w-5" aria-hidden /></button>
        </div>
        {clauses.length === 0 && <p className="mt-6 text-sm text-navy-soft">No clause is cited yet.</p>}
        <ul className="mt-6 space-y-5">
          {clauses.map((c) => (
            <li key={c.clause_id}>
              <p className="font-bold"><span className="mr-2 font-mono text-royal">{c.clause_id}</span>{c.title}</p>
              <blockquote className="mt-2 rounded-2xl bg-sky-tint p-4 text-[15px] leading-relaxed text-navy ring-1 ring-line">“{c.text}”</blockquote>
            </li>
          ))}
        </ul>
        <p className="mt-5 text-xs text-navy-soft">Verbatim from the policy contract.</p>
      </aside>
    </div>
  );
}

export default function CitationDrawer({ claim, id, onClose }: { claim: ClaimDetail; id: string | null; onClose: () => void }) {
  useEscape(onClose);
  if (!id) return null;
  const ev = claim.evidence_store.evidences.find((e) => e.evidence_id === id);
  const clause = claim.clauses.find((c) => c.clause_id === id);
  const file = ev?.file_id ? claim.files.find((f) => f.file_id === ev.file_id) : undefined;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-navy/30" onClick={onClose}>
      <aside className="h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-2xl" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label={id}>
        <div className="flex items-start justify-between">
          <div className="flex items-center gap-3">
            {clause ? <BookOpen className="h-6 w-6 text-royal" /> : <FileSearch className="h-6 w-6 text-royal" />}
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-navy-soft">{clause ? "Contract clause" : "Evidence"}</p>
              <p className="font-mono text-lg font-bold">{id}</p>
            </div>
          </div>
          <button className="btn-ghost" onClick={onClose} aria-label="Close" autoFocus><X className="h-5 w-5" aria-hidden /></button>
        </div>

        {clause && (
          <div className="mt-6">
            <p className="text-lg font-bold">{clause.title}</p>
            <blockquote className="mt-3 rounded-2xl bg-sky-tint p-4 text-[15px] leading-relaxed text-navy ring-1 ring-line">“{clause.text}”</blockquote>
            <p className="mt-3 text-xs text-navy-soft">Verbatim from the policy contract · selected by {clause.selected_by} · retrieval score {clause.score.toFixed(2)}</p>
          </div>
        )}

        {ev && (
          <div className="mt-6 space-y-4">
            <p className="text-[15px] leading-relaxed">{ev.claim}</p>
            {file && file.kind === "image" && file.status === "ok" && (
              <img src={apiUrl(file.url)} alt={file.original_name} className="w-full rounded-2xl ring-1 ring-blue-100" />
            )}
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              <dt className="text-navy-soft">Source</dt><dd className="font-medium">{SOURCE_LABEL[ev.source_type] ?? ev.source_type}{file ? ` · ${file.original_name}` : ""}</dd>
              <dt className="text-navy-soft">Reference</dt><dd className="break-all font-mono text-xs">{ev.source_ref}</dd>
              <dt className="text-navy-soft">Read by</dt><dd>{ev.agent}{ev.mock && <span className="ml-2 rounded bg-amber-100 px-1.5 text-xs text-amber-800">mock</span>}</dd>
              <dt className="text-navy-soft">Confidence</dt>
              <dd className="flex items-center gap-2">
                <span className="h-2 w-28 overflow-hidden rounded-full bg-blue-100"><span className="block h-full bg-royal" style={{ width: `${ev.confidence * 100}%` }} /></span>
                {Math.round(ev.confidence * 100)}%
              </dd>
            </dl>
            <div>
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-navy-soft">Extracted values</p>
              <table className="w-full text-sm">
                <tbody>
                  {Object.entries(ev.attributes).map(([k, v]) => (
                    <tr key={k} className="border-t border-blue-50">
                      <td className="py-1.5 pr-3 text-navy-soft">{k}</td>
                      <td className="py-1.5 font-mono text-xs">{typeof v === "object" ? JSON.stringify(v) : String(v)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {!ev && !clause && <p className="mt-6 text-sm text-navy-soft">This reference is not in the file.</p>}
      </aside>
    </div>
  );
}
