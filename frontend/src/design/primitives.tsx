import { AlertTriangle, ArrowRight, CheckCircle2, Info, Loader2, XCircle, type LucideIcon } from "lucide-react";
import type { ButtonHTMLAttributes, CSSProperties, ReactNode } from "react";

export function Card({ children, className = "", as: Tag = "section" }: { children: ReactNode; className?: string; as?: "section" | "div" | "aside" | "article" }) {
  return <Tag className={`card ${className}`}>{children}</Tag>;
}

/** Right-hand column: a stack of cards that drops under the main card below lg. */
export function SidePanel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <aside className={`flex flex-col gap-5 ${className}`}>{children}</aside>;
}

/** Main card + side panel grid (side panel under the main card below lg). */
export function TwoColumn({ main, side, sideWidth = "400px" }: { main: ReactNode; side: ReactNode; sideWidth?: string }) {
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_var(--side)]" style={{ "--side": sideWidth } as CSSProperties}>
      <div className="min-w-0">{main}</div>
      {side}
    </div>
  );
}

export function CardTitle({ icon, children, className = "" }: { icon?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <h2 className={`flex items-center gap-3 text-[19px] font-bold text-navy ${className}`}>
      {icon}
      {children}
    </h2>
  );
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { busy?: boolean; arrow?: boolean; icon?: ReactNode };

export function PrimaryButton({ children, busy, arrow = true, icon, className = "", ...rest }: BtnProps) {
  return (
    <button className={`btn-primary ${className}`} {...rest}>
      {busy ? <Loader2 className="h-5 w-5 animate-spin" aria-hidden /> : icon}
      {children}
      {arrow && !busy && <ArrowRight className="h-5 w-5" aria-hidden />}
    </button>
  );
}

export function SecondaryButton({ children, busy, icon, className = "", ...rest }: Omit<BtnProps, "arrow">) {
  return (
    <button className={`btn-secondary ${className}`} {...rest}>
      {busy ? <Loader2 className="h-5 w-5 animate-spin text-royal" aria-hidden /> : icon}
      {children}
    </button>
  );
}

/** Outlined pill used for demo claims and filters. */
export function ChipButton({ children, busy, icon, className = "", ...rest }: Omit<BtnProps, "arrow">) {
  return (
    <button className={`chip-outline ${className}`} {...rest}>
      {busy ? <Loader2 className="h-4 w-4 animate-spin text-royal" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export function InfoBanner({ children, tone = "info", icon, className = "" }: { children: ReactNode; tone?: "info" | "warn"; icon?: ReactNode; className?: string }) {
  const cls = tone === "warn" ? "bg-warn-tint text-warn ring-amber-200" : "bg-sky-tint text-navy ring-line/60";
  return (
    <div className={`flex items-start gap-3.5 rounded-2xl px-5 py-4 ring-1 ${cls} ${className}`} role={tone === "warn" ? "alert" : undefined}>
      {icon ?? (tone === "warn"
        ? <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warn-icon" aria-label="Warning" />
        : <Info className="mt-0.5 h-5 w-5 shrink-0 fill-royal text-white" aria-label="Information" />)}
      <div className="text-body leading-relaxed">{children}</div>
    </div>
  );
}

export type Tone = "ok" | "no" | "warn" | "info";

export const TONE: Record<Tone, { box: string; text: string; icon: string; Icon: LucideIcon; label: string }> = {
  ok: { box: "bg-ok-tint ring-emerald-200", text: "text-ok", icon: "text-ok-icon", Icon: CheckCircle2, label: "Covered" },
  no: { box: "bg-no-tint ring-slate-200", text: "text-no", icon: "text-no-icon", Icon: XCircle, label: "Not covered" },
  warn: { box: "bg-warn-tint ring-amber-200", text: "text-warn", icon: "text-warn-icon", Icon: AlertTriangle, label: "Needs a review" },
  info: { box: "bg-sky-tint ring-line", text: "text-navy", icon: "text-royal", Icon: Info, label: "Processing" },
};

/** Decision banner: icon + title + one reason. The words always carry the status, the colour only repeats it. */
export function StatusBanner({ tone, title, children }: { tone: Tone; title: ReactNode; children?: ReactNode }) {
  const t = TONE[tone];
  return (
    <div className={`flex items-start gap-4 rounded-2xl px-5 py-4 ring-1 ${t.box}`}>
      <t.Icon className={`mt-0.5 h-6 w-6 shrink-0 ${t.icon}`} aria-hidden />
      <div>
        <p className={`text-[17px] font-bold ${t.text}`}>{title}</p>
        {children && <p className="mt-0.5 text-body leading-relaxed text-navy-soft">{children}</p>}
      </div>
    </div>
  );
}

/** Light-blue rounded square holding an icon (side panels, finding cards). */
export function IconTile({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`flex shrink-0 items-center justify-center rounded-2xl bg-sky-chip text-royal ${className}`}>{children}</span>;
}
