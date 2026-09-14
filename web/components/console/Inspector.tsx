"use client";

import { useMemo, useState } from "react";
import { InspectorDrawer } from "./InspectorDrawer";
import { CellOverview, SiteOverview, FeederOverview } from "./drawer/DrawerOverview";
import { TelemetryRows } from "./drawer/TelemetryRows";
import { DrawerPowerFlow } from "./drawer/DrawerPowerFlow";
import { DrawerActions } from "./drawer/DrawerActions";
import { DrawerLog } from "./drawer/DrawerLog";
import type { Selection } from "@/lib/console/selection";
import type { TickRecord } from "@/lib/store/ringBuffer";
import { cellTelemetryRows, siteTelemetryRows, feederTelemetryRows } from "@/lib/console/telemetry";
import { islandPathToCell } from "@/lib/console/islandPath";
import { usePowerflowQuery, useCellOverrideMutation, useCityQuery } from "@/lib/api/queries";
import { useOperatorLogStore, entriesForCell } from "@/lib/store/operatorLogStore";

/** Derived from `useCityQuery`'s own return type rather than `components["schemas"]["City"]` directly
 * — openapi-fetch's inference through TanStack Query widens `bbox`'s tuple to `number[]`, so matching
 * the hook's actual shape avoids a spurious structural mismatch at the call site. */
type City = NonNullable<ReturnType<typeof useCityQuery>["data"]>;

interface InspectorProps {
  selection: Selection;
  city: City;
  tick: TickRecord | undefined;
  runId: string | null;
  mode: "emergency" | "normal";
  /** SCADA-lost mode (docs/briefs/S6-lumen-web.md item 5) — disables remote breaker (shed/restore)
   * controls in the Actions tab regardless of the cell's own energised state. */
  degraded: boolean;
  onClose: () => void;
}

/** Routes one map/table selection (cell, site or feeder) to the inspector drawer's tab content —
 * the piece `docs/briefs/S6-lumen-web.md` item 2 asked for on top of S5's Overview-only shell. */
export function Inspector({ selection, city, tick, runId, mode, degraded, onClose }: InspectorProps) {
  const { data: powerflow } = usePowerflowQuery(runId, tick?.tick ?? null);
  const shedOrRestore = useCellOverrideMutation(runId);
  const appendLog = useOperatorLogStore((s) => s.append);
  const logEntries = useOperatorLogStore((s) => s.entries);
  // Reset by page.tsx keying this component on `selectionKey(selection)`, so a fresh cell always
  // starts with no stale error from a previous one.
  const [actionError, setActionError] = useState<string | null>(null);

  const cellsById = useMemo(() => new Map(city.cells.map((c) => [c.id, c])), [city]);
  const sitesById = useMemo(() => new Map(city.sites.map((s) => [s.id, s])), [city]);

  if (selection.kind === "cell") {
    const cell = cellsById.get(selection.id);
    if (!cell) return null;
    const tierRows = tick?.cells.filter((c) => c.cell_id === selection.id) ?? [];
    const servedKw = tierRows.reduce((s, r) => s + r.essential_served_kw, 0);
    const shedKw = tierRows.reduce((s, r) => s + r.essential_shed_kw, 0);
    const energised = tick?.energised_cell_ids.includes(selection.id) ?? cell.energised;
    const state = energised ? "energised" : tick?.forced_off_cell_ids.includes(selection.id) ? "rotation-on" : "dark";
    const pathResult = tick ? islandPathToCell(selection.id, tick.islands, city.edges, tick.damaged_edges, cellsById) : null;

    return (
      <InspectorDrawer
        title={selection.id}
        breadcrumb={`Tallinn › ${cell.district_id} › ${selection.id}`}
        badge={mode === "emergency" ? state : "grid"}
        onClose={onClose}
        overview={<CellOverview cell={cell} servedKw={servedKw} shedKw={shedKw} state={state} />}
        telemetry={<TelemetryRows rows={cellTelemetryRows(selection.id, tick, powerflow, energised)} />}
        powerFlow={<DrawerPowerFlow result={pathResult} />}
        actions={
          <DrawerActions
            cellId={selection.id}
            energised={energised}
            disabledReason={degraded ? "Remote breaker control is disabled while the SCADA link is lost." : null}
            actionError={actionError}
            pending={shedOrRestore.isPending}
            onShed={() => {
              setActionError(null);
              shedOrRestore.mutate(
                { cellId: selection.id, op: "shed", tick: tick?.tick ?? 0 },
                {
                  onSuccess: () => appendLog({ runId: runId ?? "", cellId: selection.id, tick: tick?.tick ?? 0, kind: "cell_shed", detail: `Operator shed ${selection.id}` }),
                  onError: () => setActionError("Failed to shed the cell — the run may be unavailable. Try again."),
                },
              );
            }}
            onRestore={() => {
              setActionError(null);
              shedOrRestore.mutate(
                { cellId: selection.id, op: "restore", tick: tick?.tick ?? 0 },
                {
                  onSuccess: () => appendLog({ runId: runId ?? "", cellId: selection.id, tick: tick?.tick ?? 0, kind: "cell_restore", detail: `Operator restored ${selection.id}` }),
                  onError: () => setActionError("Failed to restore the cell — the run may be unavailable. Try again."),
                },
              );
            }}
          />
        }
        log={<DrawerLog entries={entriesForCell(logEntries, runId, selection.id)} />}
      />
    );
  }

  if (selection.kind === "site") {
    const site = sitesById.get(selection.id);
    if (!site) return null;
    const hostEnergised = tick?.energised_cell_ids.includes(site.cell_id) ?? true;
    return (
      <InspectorDrawer
        title={site.name || site.id}
        breadcrumb={`Tallinn › ${site.cell_id} › ${site.id}`}
        badge={site.tier}
        onClose={onClose}
        overview={<SiteOverview site={site} />}
        telemetry={<TelemetryRows rows={siteTelemetryRows(site.cell_id, tick, powerflow, hostEnergised)} />}
        log={<DrawerLog entries={entriesForCell(logEntries, runId, site.cell_id)} />}
      />
    );
  }

  // Feeder
  const edge = city.edges.find((e) => (e.a === selection.a && e.b === selection.b) || (e.a === selection.b && e.b === selection.a));
  return (
    <InspectorDrawer
      title={`${selection.a} ↔ ${selection.b}`}
      breadcrumb={`Tallinn › feeder`}
      onClose={onClose}
      overview={<FeederOverview a={selection.a} b={selection.b} capKw={edge?.cap_kw ?? 0} energised={edge?.energised ?? true} />}
      telemetry={<TelemetryRows rows={feederTelemetryRows(selection.a, selection.b, powerflow)} />}
    />
  );
}
