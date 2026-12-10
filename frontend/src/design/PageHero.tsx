import type { ReactNode } from "react";
import carPng800 from "../assets/car-800.png";
import carWebp800 from "../assets/car-800.webp";
import carPng from "../assets/car.png";
import carWebp from "../assets/car.webp";
import { HeroScene } from "./illustrations";

/** The hero car: WebP with PNG fallback, 800/1600 px, fixed intrinsic size (1600x590) so nothing shifts. */
export function CarPicture({ className = "", eager = true }: { className?: string; eager?: boolean }) {
  const sizes = "(min-width: 1024px) 620px, (min-width: 768px) 46vw, 88vw";
  return (
    <picture>
      <source type="image/webp" srcSet={`${carWebp800} 800w, ${carWebp} 1600w`} sizes={sizes} />
      <img
        src={carPng}
        srcSet={`${carPng800} 800w, ${carPng} 1600w`}
        sizes={sizes}
        width={1600}
        height={590}
        loading={eager ? "eager" : "lazy"}
        fetchPriority={eager ? "high" : "auto"}
        decoding="async"
        alt="Blue sedan in front of a city skyline (illustration)"
        className={className}
      />
    </picture>
  );
}

/** Pill above the hero title: "Fast · Secure · Reliable", "Claim #…", "Back to My Claims". */
export function HeroBadge({ icon, children }: { icon?: ReactNode; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2.5 rounded-full bg-sky-chip/90 py-2 pl-3 pr-5 text-body font-medium text-navy shadow-sm ring-1 ring-white/70">
      {icon}
      {children}
    </span>
  );
}

interface PageHeroProps {
  badge?: ReactNode;
  title: ReactNode;
  subtitle?: ReactNode;
  /** Large status icon shown left of the title (result page). */
  leading?: ReactNode;
  /** Extra visuals over the car (shield, elapsed-time card). */
  overlay?: ReactNode;
  /** compact = no car (agent portal, dense pages). */
  compact?: boolean;
  /** give the text more room than the car (long titles with a leading icon) */
  wideText?: boolean;
  children?: ReactNode;
}

/**
 * Page header of every v2 page: text on the left, the car in a skyline-and-water scene on the right.
 * The scene bleeds to the right edge of the viewport and up behind the site header (88 px).
 * On phones the car sits above the title, smaller.
 */
export default function PageHero({ badge, title, subtitle, leading, overlay, compact = false, wideText = false, children }: PageHeroProps) {
  return (
    <section className={`relative ${compact ? "pb-6 pt-4" : "pb-6 md:min-h-[290px] md:pb-10"}`}>
      <div
        className={`pointer-events-none absolute -top-[88px] right-[calc(50%-50vw)] ${compact ? "h-[calc(100%+88px)] w-[min(60vw,900px)] opacity-60" : "h-[300px] w-screen md:h-[calc(100%+88px+24px)] lg:w-[min(64vw,1020px)]"}`}
      >
        <HeroScene className="h-full w-full" city={!compact} />
      </div>

      <div className={`relative grid items-center gap-4 ${compact ? "" : wideText ? "md:grid-cols-[minmax(0,1.25fr)_minmax(0,0.9fr)]" : "md:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]"}`}>
        {!compact && (
          <div className="relative mx-auto h-[150px] w-full max-w-[400px] md:order-2 md:mx-0 md:h-[250px] md:max-w-none">
            <CarPicture className="absolute bottom-0 right-1/2 h-auto w-[92%] translate-x-1/2 drop-shadow-[0_18px_22px_rgba(15,42,148,0.18)] md:right-0 md:w-[min(100%,620px)] md:translate-x-0" />
            {overlay}
          </div>
        )}
        <div className="relative md:order-1">
          {badge && <div className="mb-5">{badge}</div>}
          <div className="flex items-center gap-5">
            {leading}
            <div className="min-w-0">
              <h1 className={`font-extrabold leading-[1.1] tracking-tight text-navy ${wideText ? "text-[2rem] sm:text-[2.5rem] xl:text-[3rem]" : "text-[2.25rem] sm:text-[2.75rem] lg:text-hero"}`}>{title}</h1>
              {subtitle && <p className="mt-3 max-w-xl text-[17px] leading-relaxed text-navy-soft sm:text-lg">{subtitle}</p>}
            </div>
          </div>
          {children}
        </div>
      </div>
    </section>
  );
}
