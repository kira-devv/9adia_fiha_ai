import { AlertTriangle, Loader2 } from "lucide-react";

export { InfoBanner } from "../design/primitives";
import type { ReactNode } from "react";

export function Pill({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${className}`}>{children}</span>;
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 py-20 text-navy-soft">
      <Loader2 className="h-5 w-5 animate-spin text-royal" /> {label}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="card mx-auto max-w-xl p-8 text-center">
      <AlertTriangle className="mx-auto h-8 w-8 text-warn-icon" aria-hidden />
      <p className="mt-3 font-semibold">Something went wrong</p>
      <p className="mt-1 text-sm text-navy-soft">{message}</p>
      {onRetry && <button className="btn-outline mt-5" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="card p-10 text-center">
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-2 text-sm text-navy-soft">{children}</div>}
    </div>
  );
}
