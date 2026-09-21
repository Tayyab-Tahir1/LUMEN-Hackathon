import type { WeekOnWeek } from "@/lib/citizen/everydayView";
import { Card } from "../ui/Card";

interface WeekOnWeekBarsProps {
  weekOnWeek: WeekOnWeek;
}

/** "Week-on-week bars" (docs/briefs/S8-lumen-web.md item 6): this week vs last week total kWh, one
 * axis, two labelled bars, no dual axis. */
export function WeekOnWeekBars({ weekOnWeek }: WeekOnWeekBarsProps) {
  const { this_week_kwh: thisWeek, last_week_kwh: lastWeek, delta_pct: deltaPct } = weekOnWeek;
  const max = Math.max(thisWeek, lastWeek, 0.1);
  const up = deltaPct >= 0;

  return (
    <Card>
      <div className="flex items-baseline justify-between">
        <span className="text-[15px] font-semibold text-citizen-ink">This week vs last</span>
        <span className="font-mono-tabular text-[13px]" style={{ color: up ? "#c9622a" : "#2fa84f" }}>
          {up ? "+" : ""}
          {deltaPct.toFixed(1)}%
        </span>
      </div>
      <div className="mt-3 flex items-end gap-4" style={{ height: 72 }}>
        {[
          { label: "Last week", kwh: lastWeek, color: "#e7e1d6" },
          { label: "This week", kwh: thisWeek, color: "var(--citizen-accent)" },
        ].map((bar) => (
          <div key={bar.label} className="flex flex-1 flex-col items-center gap-1.5">
            <span className="font-mono-tabular text-[11px] text-citizen-ink/55">{bar.kwh.toFixed(0)} kWh</span>
            <div className="flex w-10 flex-1 items-end">
              <div className="w-full rounded-t-sm" style={{ height: `${Math.max(4, (bar.kwh / max) * 100)}%`, background: bar.color }} />
            </div>
            <span className="text-[10.5px] text-citizen-ink/45">{bar.label}</span>
          </div>
        ))}
      </div>
    </Card>
  );
}
