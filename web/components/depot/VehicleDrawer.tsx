import type { DepotVehicleRow } from "@/lib/depot/depotVehicles";
import { Button } from "@/components/ui/Button";

interface VehicleDrawerProps {
  row: DepotVehicleRow;
  onClose: () => void;
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between border-b border-console-line py-2 text-[12px] last:border-0">
      <span className="text-console-ink-3">{label}</span>
      <span className="font-mono-tabular text-console-ink">{value}</span>
    </div>
  );
}

/** Vehicle inspector (depot-vehicle.png), simplified to the telemetry rows -- the bay/charger yard
 * plan diagram and full network-path graphic are not built this session (see the S7 report's
 * remaining-gaps list); "Show on city map" and "Network path" are named here as a known gap. */
export function VehicleDrawer({ row, onClose }: VehicleDrawerProps) {
  return (
    <div className="w-[360px] shrink-0 border-l border-console-line bg-[var(--drawer-bg)] p-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-[11px] text-console-ink-3">{row.bay} · {row.fleetType}</p>
          <p className="text-[15px] font-semibold text-console-ink">{row.vehicleId} · {row.modelLabel}</p>
        </div>
        <button onClick={onClose} className="text-console-ink-3 hover:text-console-ink" aria-label="Close">
          ✕
        </button>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-3">
        <div className="rounded-[var(--radius-sm)] border border-console-line p-2">
          <p className="text-[10.5px] text-console-ink-3">SOC</p>
          <p className="font-mono-tabular text-[18px] font-semibold text-console-ink">{row.socPct}%</p>
        </div>
        <div className="rounded-[var(--radius-sm)] border border-console-line p-2">
          <p className="text-[10.5px] text-console-ink-3">COMMITTED</p>
          <p className="font-mono-tabular text-[18px] font-semibold text-console-ink">{row.committedKwh ?? 0} kWh</p>
        </div>
      </div>
      <div className="mt-4">
        <Row label="Cluster" value={row.clusterId} />
        <Row label="Cell" value={row.cellId} />
        <Row label="Energy" value={`${row.energyKwh} / ${row.capacityKwh} kWh`} />
        <Row label="Charger" value={`${row.chargerKw} kW`} />
        <Row label="State" value={row.state} />
      </div>
      <div className="mt-4 flex flex-col gap-2">
        <Button variant="default" disabled title="Not built this session — see remaining gaps">
          Exclude from dispatch
        </Button>
        <Button variant="ghost" disabled title="Not built this session — see remaining gaps">
          Show on city map
        </Button>
      </div>
    </div>
  );
}
