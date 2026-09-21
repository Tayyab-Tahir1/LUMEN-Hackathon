"use client";

import { useEffect, useMemo, useState } from "react";
import { LumenMark } from "@/components/ui/LumenMark";
import { useDepotsQuery } from "@/lib/api/citizenQueries";
import { synthesizeDepotVehicles, type DepotClusterInput, type DepotVehicleRow } from "@/lib/depot/depotVehicles";
import { loadCurrentRunId } from "@/lib/citizen/currentRun";
import { useLatestDepotTick } from "@/lib/depot/useLatestDepotTick";
import { DepotKpiStrip } from "./DepotKpiStrip";
import { VehicleTable } from "./VehicleTable";
import { VehicleDrawer } from "./VehicleDrawer";

/** `/depot`: fleet-manager view (depot.png). Source per the brief: `GET /depots/{city}` (static
 * bus/van cluster inventory) joined with the linked run's latest `tick.der` for live SoC/setpoint
 * (same `?run=`-linked session the citizen crisis assistant uses, see lib/citizen/currentRun.ts —
 * a fleet manager arriving from the same demo session sees the same live run). */
export function DepotView() {
  const { data: depots, isLoading } = useDepotsQuery("tallinn");
  // Read after mount, not during render (S7 fix round item 15): localStorage isn't available
  // during SSR, so reading it in a render-time `useMemo` would make the server-rendered HTML
  // (always "no run linked") diverge from the client's first paint whenever a run really is
  // linked -- a hydration mismatch.
  const [runId, setRunId] = useState<string | null>(null);
  // localStorage is unavailable during SSR -- there's no "derive during render" alternative for a
  // client-only value read once on mount.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setRunId(loadCurrentRunId()), []);
  const { data: tick } = useLatestDepotTick(runId);
  const [selected, setSelected] = useState<DepotVehicleRow | null>(null);

  const derByAssetId = useMemo(() => new Map((tick?.der ?? []).map((d) => [d.asset_id, d])), [tick]);

  const rows = useMemo(() => {
    if (!depots) return [];
    return depots.depots
      .filter((d) => d.kind === "ev_cluster" && (d.fleet_type === "bus" || d.fleet_type === "van"))
      .flatMap((cluster) => {
        const live = derByAssetId.get(cluster.asset_id);
        const input: DepotClusterInput = {
          assetId: cluster.asset_id,
          cellId: cluster.cell_id,
          fleetType: cluster.fleet_type as "bus" | "van",
          nVehicles: cluster.n_vehicles ?? 0,
          capacityKwhTotal: cluster.capacity_kwh ?? 0,
          chargerKw: cluster.charger_kw ?? null,
          liveSocFraction: live?.soc ?? null,
          liveSetpointKw: live?.setpoint_kw ?? null,
        };
        return synthesizeDepotVehicles(input);
      });
  }, [depots, derByAssetId]);

  return (
    <>
      <header className="flex items-center gap-3 border-b border-console-line px-4 py-3">
        <LumenMark size={22} />
        <span className="text-[13px] font-semibold">Lumen · Fleet depot</span>
        <span className="ml-2 rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-[11px] text-console-ink-2">
          TLT Peterburi tee depot
        </span>
        {!runId && (
          <span className="ml-auto text-[11px] text-console-ink-3">No live run linked — showing static fleet inventory only.</span>
        )}
      </header>

      <DepotKpiStrip rows={rows} />

      <div className="flex min-h-0 flex-1">
        <div className="min-w-0 flex-1 overflow-auto">
          {isLoading ? (
            <p className="p-6 text-[13px] text-console-ink-3">Loading depot inventory…</p>
          ) : (
            <>
              {rows.length > 0 && (
                <p className="border-b border-console-line px-3 py-1.5 text-[10.5px] text-console-ink-3">
                  Per-vehicle rows are modelled from cluster totals (SoC, bay, state) — the MILP dispatches
                  clusters, not individual vehicles; there is no per-vehicle telemetry.
                </p>
              )}
              <VehicleTable rows={rows} selectedId={selected?.vehicleId ?? null} onSelect={setSelected} />
            </>
          )}
        </div>
        {selected && <VehicleDrawer row={selected} onClose={() => setSelected(null)} />}
      </div>
    </>
  );
}
