import { ArrowLeft, Briefcase } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import PageHero, { HeroBadge } from "./PageHero";

/** Compact v2 hero for the agent portal: no car, badge + optional back link, title, subtitle and actions. */
export default function AgentHeader({ title, subtitle, back, actions }: {
  title: ReactNode; subtitle?: ReactNode; back?: { to: string; label: string }; actions?: ReactNode;
}) {
  return (
    <PageHero
      compact
      badge={
        <div className="flex flex-wrap items-center gap-3">
          <HeroBadge icon={<Briefcase className="h-5 w-5 text-royal" aria-hidden />}>Agent portal</HeroBadge>
          {back && <Link to={back.to} className="btn-ghost text-body"><ArrowLeft className="h-4 w-4" aria-hidden /> {back.label}</Link>}
        </div>
      }
      title={<span className="text-[2rem] sm:text-[2.5rem]">{title}</span>}
      subtitle={subtitle}
    >
      {actions && <div className="mt-4 flex flex-wrap items-center gap-2">{actions}</div>}
    </PageHero>
  );
}
