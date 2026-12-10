// Original SVG illustrations in the v2 blue style. No brand logos: the only insurer name is "VeriClaim Mutual".
import { useId } from "react";

/** Far-to-near skyline: [x, width, height] in a 900-wide scene whose ground line is y=300. */
const FAR: [number, number, number][] = [
  [40, 10, 26], [54, 14, 40], [72, 10, 52], [86, 16, 34], [106, 12, 62], [122, 18, 46], [144, 10, 74],
  [150, 12, 30], [166, 16, 44], [186, 10, 58], [200, 18, 38], [222, 12, 70], [238, 16, 52], [258, 10, 84],
  [272, 18, 60], [294, 12, 96], [310, 16, 72], [330, 10, 110], [344, 20, 80], [368, 12, 124], [384, 16, 92],
  [404, 12, 136], [420, 18, 100], [442, 12, 118], [458, 14, 88],
];
const NEAR: [number, number, number][] = [
  [478, 22, 104], [504, 16, 140], [524, 26, 96], [556, 18, 168], [578, 24, 122], [608, 14, 190], [626, 28, 136],
  [660, 18, 112], [684, 24, 210], [712, 16, 150], [732, 30, 176], [768, 20, 232], [792, 26, 160], [824, 18, 196],
  [846, 28, 140], [878, 22, 118],
];

export function HeroScene({ className = "", city = true }: { className?: string; city?: boolean }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 900 420" preserveAspectRatio="xMaxYMax slice" className={className} aria-hidden focusable="false">
      <defs>
        <linearGradient id={`${id}sky`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#c9d9fb" />
          <stop offset="0.7" stopColor="#e4ecfd" />
          <stop offset="1" stopColor="#eef3ff" />
        </linearGradient>
        <linearGradient id={`${id}water`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#b8cdf3" />
          <stop offset="1" stopColor="#eaf1ff" />
        </linearGradient>
        <linearGradient id={`${id}fade`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0.02" stopColor="#fff" stopOpacity="0" />
          <stop offset="0.24" stopColor="#fff" stopOpacity="1" />
        </linearGradient>
        <linearGradient id={`${id}vfade`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0.78" stopColor="#fff" stopOpacity="1" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
        <linearGradient id={`${id}reflect`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="0.5" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
        <mask id={`${id}m`}><rect width="900" height="420" fill={`url(#${id}fade)`} /></mask>
        <mask id={`${id}vm`}><rect width="900" height="420" fill={`url(#${id}vfade)`} /></mask>
        <mask id={`${id}rm`}><rect y="300" width="900" height="120" fill={`url(#${id}reflect)`} /></mask>
        <clipPath id={`${id}clip`}><path d="M900 0 H170 C80 120 110 320 330 420 H900 Z" /></clipPath>
      </defs>
      <g mask={`url(#${id}vm)`}>
      <g clipPath={`url(#${id}clip)`} mask={`url(#${id}m)`}>
        <rect width="900" height="420" fill={`url(#${id}sky)`} />
        {city && (
          <>
            <g fill="#9db4e4" opacity="0.7">{FAR.map(([x, w, h]) => <rect key={x} x={x} y={300 - h} width={w} height={h} rx="1.5" />)}</g>
            <g fill="#7f9bd6" opacity="0.62">{NEAR.map(([x, w, h]) => <rect key={x} x={x} y={300 - h} width={w} height={h} rx="2" />)}</g>
            <g fill="#89a99d" opacity="0.45">
              {[470, 520, 600, 655, 740, 810, 870].map((x) => <ellipse key={x} cx={x} cy="296" rx="16" ry="9" />)}
            </g>
          </>
        )}
        <rect y="298" width="900" height="122" fill={`url(#${id}water)`} />
        {city && (
          <g mask={`url(#${id}rm)`} fill="#7f9bd6" opacity="0.35" transform="translate(0 600) scale(1 -1)">
            {NEAR.map(([x, w, h]) => <rect key={x} x={x} y={300 - h * 0.7} width={w} height={h * 0.7} />)}
          </g>
        )}
        <g stroke="#ffffff" strokeLinecap="round" opacity="0.7">
          {[[300, 330, 420], [470, 356, 640], [360, 386, 560], [620, 340, 760]].map(([x1, y, x2]) => (
            <line key={`${x1}-${y}`} x1={x1} y1={y} x2={x2} y2={y} strokeWidth="2" />
          ))}
        </g>
      </g>
      {/* the large curved light band of the mockups */}
      <path d="M150 -10 C60 130 110 330 360 430" fill="none" stroke="#ffffff" strokeOpacity="0.85" strokeWidth="26" />
      <path d="M560 430 C700 360 820 340 920 330" fill="none" stroke="#ffffff" strokeOpacity="0.55" strokeWidth="40" />
      </g>
    </svg>
  );
}

export function Shield({ className = "", tone = "blue", label }: { className?: string; tone?: "blue" | "green"; label?: string }) {
  const id = useId().replace(/:/g, "");
  const [a, b] = tone === "green" ? ["#4ade80", "#16a34a"] : ["#6b9bff", "#1d4ed8"];
  return (
    <svg viewBox="0 0 120 140" className={className} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <defs>
        <linearGradient id={`${id}g`} x1="0" y1="0" x2="0.4" y2="1">
          <stop offset="0" stopColor={a} />
          <stop offset="1" stopColor={b} />
        </linearGradient>
        <linearGradient id={`${id}h`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="0.55" />
          <stop offset="0.6" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d="M60 4 L112 22 V62 C112 98 90 122 60 136 C30 122 8 98 8 62 V22 Z" fill="#ffffff" fillOpacity="0.85" />
      <path d="M60 12 L104 27 V62 C104 93 85 114 60 127 C35 114 16 93 16 62 V27 Z" fill={`url(#${id}g)`} />
      <path d="M60 12 L104 27 V50 C80 58 46 46 16 62 V27 Z" fill={`url(#${id}h)`} />
      <path d="M38 68 L54 84 L84 52" fill="none" stroke="#fff" strokeWidth="11" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** A sheet of paper with lines and a check badge: "Your claim, our priority". */
export function DocCheck({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 96 104" className={className} aria-hidden>
      <rect x="10" y="6" width="62" height="80" rx="8" fill="#eaf0fe" stroke="#c9d7f7" strokeWidth="2" transform="rotate(-6 41 46)" />
      <g transform="rotate(-6 41 46)" stroke="#9fb6ea" strokeWidth="4" strokeLinecap="round">
        <line x1="22" y1="24" x2="56" y2="24" /><line x1="22" y1="36" x2="60" y2="36" /><line x1="22" y1="48" x2="48" y2="48" /><line x1="22" y1="60" x2="54" y2="60" />
      </g>
      <circle cx="70" cy="78" r="18" fill="#1d4ed8" stroke="#fff" strokeWidth="4" />
      <path d="M62 78 L68 84 L79 72" fill="none" stroke="#fff" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** Generic repair estimate (shown when the estimate is a PDF or TXT, not a photo). Values are drawn, not invented. */
export function EstimatePaper({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 200 120" preserveAspectRatio="xMidYMid slice" className={className} aria-hidden>
      <rect width="200" height="120" fill="#e9effc" />
      <g transform="rotate(-8 100 70)">
        <rect x="42" y="14" width="120" height="120" rx="6" fill="#fff" stroke="#cdd9f3" strokeWidth="1.5" />
        <text x="58" y="38" fontFamily="inherit" fontSize="13" fontWeight="800" fill="#1e2b5c" letterSpacing="1">ESTIMATE</text>
        <g stroke="#b8c7ea" strokeWidth="3" strokeLinecap="round">
          <line x1="58" y1="52" x2="140" y2="52" /><line x1="58" y1="62" x2="124" y2="62" />
          <line x1="58" y1="76" x2="100" y2="76" /><line x1="118" y1="76" x2="142" y2="76" />
          <line x1="58" y1="86" x2="96" y2="86" /><line x1="118" y1="86" x2="142" y2="86" />
          <line x1="58" y1="96" x2="104" y2="96" /><line x1="118" y1="96" x2="142" y2="96" />
        </g>
      </g>
    </svg>
  );
}

/** Policy document of the fictional insurer "VeriClaim Mutual". Deliberately no other insurer's mark. */
export function PolicyDoc({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 200 120" preserveAspectRatio="xMidYMid slice" className={className} aria-hidden>
      <rect width="200" height="120" fill="#e9effc" />
      <rect x="18" y="16" width="112" height="112" rx="6" fill="#fff" stroke="#cdd9f3" strokeWidth="1.5" transform="rotate(-4 74 72)" />
      <g transform="rotate(4 120 70)">
        <rect x="58" y="10" width="124" height="120" rx="6" fill="#ffffff" stroke="#cdd9f3" strokeWidth="1.5" />
        <rect x="58" y="10" width="124" height="34" rx="6" fill="#1d4ed8" />
        <rect x="58" y="36" width="124" height="8" fill="#1d4ed8" />
        <path d="M76 18 L86 21.5 V28 C86 34 82 38 76 40 C70 38 66 34 66 28 V21.5 Z" fill="#fff" />
        <path d="M71.5 28.5 L75 32 L81 25.5" fill="none" stroke="#1d4ed8" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        <text x="92" y="26" fontFamily="inherit" fontSize="10" fontWeight="800" fill="#fff">VeriClaim</text>
        <text x="92" y="37" fontFamily="inherit" fontSize="8" fontWeight="600" fill="#dbe6ff">Mutual · Policy</text>
        <g stroke="#b8c7ea" strokeWidth="3" strokeLinecap="round">
          <line x1="70" y1="58" x2="168" y2="58" /><line x1="70" y1="70" x2="152" y2="70" /><line x1="70" y1="82" x2="162" y2="82" /><line x1="70" y1="94" x2="140" y2="94" />
        </g>
      </g>
    </svg>
  );
}

/** Shield with sparkles: "Verified sources" / "Your claim is in good hands". */
export function ShieldSparkles({ className = "" }: { className?: string }) {
  const stars: [number, number, number][] = [[42, 36, 7], [150, 28, 6], [160, 76, 5], [36, 86, 5], [58, 104, 4], [146, 104, 4]];
  return (
    <div className={`relative ${className}`} aria-hidden>
      <svg viewBox="0 0 200 120" preserveAspectRatio="xMidYMid meet" className="absolute inset-0 h-full w-full">
        {stars.map(([x, y, r]) => (
          <path key={`${x}${y}`} d={`M${x} ${y - r} L${x + r * 0.28} ${y - r * 0.28} L${x + r} ${y} L${x + r * 0.28} ${y + r * 0.28} L${x} ${y + r} L${x - r * 0.28} ${y + r * 0.28} L${x - r} ${y} L${x - r * 0.28} ${y - r * 0.28} Z`} fill="#4f7ff0" />
        ))}
      </svg>
      <Shield className="absolute left-1/2 top-1/2 h-[68%] -translate-x-1/2 -translate-y-1/2" />
    </div>
  );
}
