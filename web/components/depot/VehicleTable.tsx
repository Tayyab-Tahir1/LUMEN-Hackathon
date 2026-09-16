import type { DepotVehicleRow } from "@/lib/depot/depotVehicles";
import { Badge } from "@/components/ui/Badge";

const STATE_TONE: Record<DepotVehicleRow["state"], "good" | "default" | "warn"> = {
  discharging: "good",
  charging: "default",
  idle: "warn",
};

interface VehicleTableProps {
  rows: DepotVehicleRow[];
  selectedId: string | null;
  onSelect: (row: DepotVehicleRow) => void;
}

/** Vehicle table (depot.png): SoC bars, energy, commitment, state. Rows are per-vehicle
 * disaggregations of a cluster — see `lib/depot/depotVehicles.ts`'s docstring. */
export function VehicleTable({ rows, selectedId, onSelect }: VehicleTableProps) {
  return (
    <table className="w-full border-collapse text-[12px]">
      <thead>
        <tr className="border-b border-console-line text-left text-console-ink-3">
          <th className="px-3 py-2 font-normal">Vehicle</th>
          <th className="px-3 py-2 font-normal">Model</th>
          <th className="px-3 py-2 font-normal">Bay</th>
          <th className="px-3 py-2 font-normal">SoC</th>
          <th className="px-3 py-2 text-right font-normal">Energy</th>
          <th className="px-3 py-2 text-right font-normal">Committed</th>
          <th className="px-3 py-2 font-normal">State</th>
        </tr>
      </thead>
      <tbody className="font-mono-tabular">
        {rows.map((row) => (
          <tr
            key={row.vehicleId}
            onClick={() => onSelect(row)}
            className={`cursor-pointer border-b border-console-line hover:bg-console-panel-2 ${row.vehicleId === selectedId ? "bg-console-panel-2" : ""}`}
          >
            <td className="px-3 py-2 font-semibold">{row.vehicleId}</td>
            <td className="px-3 py-2 text-console-ink-2">{row.modelLabel}</td>
            <td className="px-3 py-2 text-console-ink-2">{row.bay}</td>
            <td className="px-3 py-2">
              <div className="flex items-center gap-2">
                <div className="h-2 w-24 rounded-sm bg-console-line-2">
                  <div
                    className="h-2 rounded-sm"
                    style={{ width: `${row.socPct}%`, background: row.socPct < 20 ? "var(--status-serious)" : "var(--source-buses)" }}
                  />
                </div>
                <span>{row.socPct}%</span>
              </div>
            </td>
            <td className="px-3 py-2 text-right">
              {row.energyKwh} / {row.capacityKwh} kWh
            </td>
            <td className="px-3 py-2 text-right">{row.committedKwh != null ? `${row.committedKwh} kWh` : "—"}</td>
            <td className="px-3 py-2">
              <Badge label={row.state} tone={STATE_TONE[row.state]} outline={false} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
