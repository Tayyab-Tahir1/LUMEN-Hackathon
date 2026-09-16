import type { DepotVehicleRow } from "@/lib/depot/depotVehicles";

interface KpiTileProps {
  label: string;
  value: string;
  hint?: string;
}

function KpiTile({ label, value, hint }: KpiTileProps) {
  return (
    <div className="flex flex-col gap-1 border-r border-console-line px-4 py-3 last:border-0">
      <span className="text-[10.5px] uppercase tracking-wide text-console-ink-3">{label}</span>
      <span className="font-mono-tabular text-[18px] font-semibold text-console-ink">{value}</span>
      {hint && <span className="text-[11px] text-console-ink-3">{hint}</span>}
    </div>
  );
}

/** KPI strip across the top of `/depot` (depot.png). Every number is derived from the fetched
 * rows, not fabricated. */
export function DepotKpiStrip({ rows }: { rows: DepotVehicleRow[] }) {
  const total = rows.length;
  const discharging = rows.filter((r) => r.state === "discharging");
  const dischargingKw = discharging.reduce((sum, r) => sum + r.chargerKw, 0);
  const committedKwh = rows.reduce((sum, r) => sum + (r.committedKwh ?? 0), 0);
  const belowFloor = rows.filter((r) => r.socPct < 20).length;

  return (
    <div className="flex flex-wrap border-b border-console-line bg-console-panel">
      <KpiTile label="Vehicles at depot" value={`${total}`} />
      <KpiTile label="Discharging now" value={`${discharging.length} · ${dischargingKw.toFixed(0)} kW`} />
      <KpiTile label="Committed to city" value={`${(committedKwh / 1000).toFixed(1)} MWh`} />
      <KpiTile label="Below reserve floor" value={`${belowFloor}`} hint="< 20% SoC" />
    </div>
  );
}
