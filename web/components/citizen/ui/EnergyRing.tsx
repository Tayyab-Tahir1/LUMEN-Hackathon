import { ringArcs, type RingSegment } from "@/lib/citizen/ringGeometry";

interface EnergyRingProps {
  segments: RingSegment[];
  centerValue: string;
  centerLabel: string;
  size?: number;
}

/** The resident app's energy-share ring (docs/design/README.md), reused for everyday mode
 * (committed / delivered / reserved) and crisis mode (discharging / available / reserve) — same
 * mark, different segment labels and colours supplied by the caller. */
export function EnergyRing({ segments, centerValue, centerLabel, size = 152 }: EnergyRingProps) {
  const cx = size / 2;
  const cy = size / 2;
  const r = size / 2 - 12;
  const arcs = ringArcs(cx, cy, r, segments);

  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${centerLabel}: ${centerValue}`}>
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="#e7e1d6" strokeWidth={14} />
        {arcs.map((arc) => (
          <path key={arc.key} d={arc.path} fill="none" stroke={arc.color} strokeWidth={14} strokeLinecap="round" />
        ))}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-mono-tabular text-[32px] font-semibold leading-none text-citizen-ink">{centerValue}</span>
        <span className="mt-1 text-[11px] uppercase tracking-wide text-citizen-ink/55">{centerLabel}</span>
      </div>
    </div>
  );
}
