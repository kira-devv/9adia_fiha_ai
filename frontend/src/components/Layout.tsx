import { Briefcase, Clock3, House, Info, UserRound, type LucideIcon } from "lucide-react";
import { Link, Outlet, useLocation } from "react-router-dom";

const NAV: { to: string; label: string; Icon: LucideIcon; active: (p: string) => boolean }[] = [
  { to: "/claim/new", label: "Home", Icon: House, active: (p) => p.startsWith("/claim/") },
  { to: "/claims", label: "My Claims", Icon: Clock3, active: (p) => p === "/claims" },
  { to: "/how-it-works", label: "How It Works", Icon: Info, active: (p) => p === "/how-it-works" },
  { to: "/agent", label: "Agent portal", Icon: Briefcase, active: (p) => p.startsWith("/agent") },
];

export default function Layout() {
  const { pathname } = useLocation();
  return (
    <div className="relative isolate flex min-h-screen flex-col">
      <svg className="pointer-events-none absolute inset-x-0 bottom-0 -z-10 h-[360px] w-full" viewBox="0 0 1440 360" preserveAspectRatio="none" aria-hidden>
        <path d="M-40 360 C300 250 760 300 1480 120 L1480 360 Z" fill="#dfe8fd" opacity="0.55" />
        <path d="M-40 300 C420 200 900 330 1480 220" fill="none" stroke="#fff" strokeWidth="34" opacity="0.7" />
      </svg>
      <header className="relative z-30">
        <div className="mx-auto flex h-[88px] max-w-[1320px] items-center gap-3 px-4 sm:px-6 lg:px-8">
          <Link to="/claim/new" className="flex items-center gap-4 rounded-lg pr-1">
            <span className="hidden h-9 w-[2px] bg-navy sm:block" aria-hidden />
            <span className="text-[24px] font-extrabold tracking-tight text-navy sm:text-[28px]">VeriClaim</span>
          </Link>
          <span className="mx-3 hidden h-9 w-px bg-navy/40 md:block" aria-hidden />
          <nav aria-label="Main" className="flex h-full flex-1 items-stretch gap-0.5 sm:gap-2 lg:gap-5">
            {NAV.map(({ to, label, Icon, active }) => {
              const on = active(pathname);
              return (
                <Link
                  key={to}
                  to={to}
                  aria-current={on ? "page" : undefined}
                  aria-label={label}
                  className={`relative flex items-center gap-2.5 px-2 text-[16px] font-medium transition sm:px-3 ${on ? "text-navy" : "text-navy/85 hover:text-royal"}`}
                >
                  <Icon className={`h-[22px] w-[22px] ${on ? "fill-navy/10 text-navy" : ""}`} strokeWidth={on ? 2.3 : 1.9} aria-hidden />
                  <span className="hidden lg:inline">{label}</span>
                  {on && <span className="absolute inset-x-1 bottom-3 h-[3px] rounded-full bg-royal" aria-hidden />}
                </Link>
              );
            })}
          </nav>
          <span
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-white shadow-md ring-1 ring-line"
            role="img"
            aria-label="Demo user (no sign-in in this prototype)"
            title="Demo user (no sign-in in this prototype)"
          >
            <UserRound className="h-6 w-6 fill-royal text-royal" aria-hidden />
          </span>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1320px] flex-1 px-4 pb-16 sm:px-6 lg:px-8">
        <Outlet />
      </main>
      <footer className="pb-8 text-center text-small text-navy-soft">
        VeriClaim Mutual is a fictional insurer. Research prototype on synthetic data. Not a real insurance decision.
      </footer>
    </div>
  );
}
