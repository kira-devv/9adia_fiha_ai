import { ArrowRight, Download } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { ClaimDetail } from "../api/types";
import ClaimResult from "../components/ClaimResult";
import { ErrorState, Loading } from "../components/ui";

export default function Result() {
  const { id } = useParams();
  const [claim, setClaim] = useState<ClaimDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    if (!id) return;
    setError(null);
    api.getClaim(id).then(setClaim).catch((e) => setError(e.message));
  }, [id]);
  useEffect(load, [load]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!claim) return <Loading label="Loading your claim…" />;
  if (claim.pipeline_state !== "done") return <Navigate to={`/claim/${claim.claim_id}/processing`} replace />;

  return (
    <ClaimResult claim={claim} footer={
      <div className="flex flex-col-reverse gap-4 sm:flex-row sm:items-center sm:justify-between">
        <a className="btn-secondary px-6 py-3.5 text-[17px]" href={api.reportPdfUrl(claim.claim_id)} download>
          <Download className="h-5 w-5 text-royal" aria-hidden /> Download Full Report
        </a>
        <Link to="/claims" className="btn-primary">View My Claims <ArrowRight className="h-5 w-5" aria-hidden /></Link>
      </div>
    } />
  );
}
