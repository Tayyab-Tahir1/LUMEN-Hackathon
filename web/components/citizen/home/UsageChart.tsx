import { PEAK_HOURS } from "@/lib/citizen/energyModel";

interface UsageChartProps {
  kwhByHour: number[];
  tip?: string;
}

/** Today's consumption bars, peak hours highlighted (docs/design/README.md: "today's usage bars,
 * peak hours in C_ACCENT"). Plain SVG rather than a chart library — 24 bars, no interaction needed
 * beyond the static read the board shows. */
export function UsageChart({ kwhByHour, tip }: UsageChartProps) {
  // Guard the empty-array case (item 16) -- `width / 0` is `Infinity`, not a crash today only
  // because `.map` over an empty array renders nothing, but that's incidental; make it explicit.
  if (kwhByHour.length === 0) {
    return <p className="text-[13px] text-citizen-ink/50">No usage data available.</p>;
  }

  const max = Math.max(...kwhByHour, 0.01);
  const totalKwh = kwhByHour.reduce((a, b) => a + b, 0);
  const width = 320;
  const height = 90;
  const barWidth = width / kwhByHour.length - 2;

  return (
    <div>
      <div className="flex items-baseline justify-between">
        <span className="text-[15px] font-semibold text-citizen-ink">Today</span>
        <span className="font-mono-tabular text-[13px] text-citizen-ink/55">{totalKwh.toFixed(1)} kWh</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} className="mt-2" role="img" aria-label="Today's hourly consumption">
        {kwhByHour.map((kwh, hour) => {
          const barHeight = Math.max(2, (kwh / max) * (height - 4));
          const x = hour * (barWidth + 2);
          return (
            <rect
              key={hour}
              x={x}
              y={height - barHeight}
              width={barWidth}
              height={barHeight}
              rx={2}
              fill={PEAK_HOURS.has(hour) ? "var(--citizen-accent)" : "#e7e1d6"}
            />
          );
        })}
      </svg>
      <div className="mt-1 flex justify-between font-mono-tabular text-[10.5px] text-citizen-ink/40">
        <span>00</span>
        <span>06</span>
        <span>12</span>
        <span>18</span>
        <span>24</span>
      </div>
      {tip && <p className="mt-3 text-[13px] leading-snug text-citizen-ink/65">{tip}</p>}
    </div>
  );
}
