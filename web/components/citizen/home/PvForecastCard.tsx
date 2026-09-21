import type { PvForecastBandPoint } from "@/lib/citizen/everydayView";
import { Card } from "../ui/Card";

interface PvForecastCardProps {
  band: PvForecastBandPoint[];
}

/** Prosumer-only PV production + forecast card (docs/briefs/S8-lumen-web.md item 6): one axis (kW),
 * a filled area under the forecast curve per docs/design/README.md's chart rules (no dual axis, no
 * stacked areas). `band` is empty for a non-PV persona/profile — the caller should not render this
 * card at all in that case. */
export function PvForecastCard({ band }: PvForecastCardProps) {
  if (band.length === 0) return null;

  const width = 320;
  const height = 90;
  const maxKw = Math.max(...band.map((p) => p.pvKw), 0.1);
  const totalKwh = band.reduce((sum, p) => sum + p.pvKw, 0);
  const stepX = width / (band.length - 1 || 1);
  const points = band.map((p, i) => `${(i * stepX).toFixed(1)},${(height - (p.pvKw / maxKw) * (height - 4)).toFixed(1)}`);
  const areaPath = `M0,${height} L${points.join(" L")} L${width},${height} Z`;

  return (
    <Card>
      <div className="flex items-baseline justify-between">
        <span className="text-[15px] font-semibold text-citizen-ink">Solar forecast</span>
        <span className="font-mono-tabular text-[13px] text-citizen-ink/55">{totalKwh.toFixed(1)} kWh today</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} className="mt-2" role="img" aria-label="PV production forecast, kW by hour">
        <path d={areaPath} fill="#e3c766" fillOpacity={0.35} />
        <polyline points={points.join(" ")} fill="none" stroke="#c9a227" strokeWidth={1.6} />
      </svg>
      <div className="mt-1 flex justify-between font-mono-tabular text-[10.5px] text-citizen-ink/40">
        <span>00</span>
        <span>06</span>
        <span>12</span>
        <span>18</span>
        <span>24</span>
      </div>
      <div className="mt-2 flex items-center gap-1.5 text-[11px] text-citizen-ink/50">
        <span className="h-2.5 w-2.5 rounded-sm" style={{ background: "#e3c766" }} />
        <span>PV forecast, kW</span>
      </div>
    </Card>
  );
}
