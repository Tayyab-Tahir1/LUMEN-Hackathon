import { Stat } from "@/components/ui/Stat";
import { formatHours, formatKw, formatMw, formatPercent } from "@/lib/format";
import type { FleetStripRow, GensetFleetRow, EssentialServedRow } from "@/lib/store/selectors";

const LOADING = "DER inventory still loading";

interface FleetStripProps {
  fleet: FleetStripRow;
  gensets: GensetFleetRow;
  essential: EssentialServedRow;
  gridImportKw: number;
  /** No PV asset is synthesised anywhere in the engine (S5 round-4 brief) — always 0, a real known
   * value, not an unknown one, so the tile shows "0 MW" rather than "—". */
  pvKw: number;
}

/**
 * Top fleet strip, the board's 8 tiles (docs/design/png/console-emergency.png): enrolled · plugged in
 * · V2G available (n · MWh) · discharging now (n · MW) · buses at depot · gensets (on · MW, fuel
 * median/min) · grid import + PV · essential served (MW / MW, %).
 *
 * Enrolled/plugged-in/V2G-MWh/buses-at-depot need the DER inventory (`GET /cities/{id}/ders`, live as
 * of the S5 round-4 API extension) joined against the tick's live DER rows by `asset_id` — until that
 * query resolves, `fleetStripSelector` returns null for them and this shows "—" rather than a bogus 0.
 */
export function FleetStrip({ fleet, gensets, essential, gridImportKw, pvKw }: FleetStripProps) {
  const essentialPct = essential.totalKw > 0 ? essential.servedKw / essential.totalKw : 0;

  return (
    <div className="grid grid-flow-col auto-cols-fr gap-4 border-b border-console-line bg-console-bg px-4 py-2.5">
      <Stat
        label="Enrolled EVs"
        value={fleet.enrolled !== null ? Math.round(fleet.enrolled).toLocaleString("en-US") : "—"}
        sub="private + fleets"
        title={fleet.enrolled === null ? LOADING : undefined}
      />
      <Stat
        label="Plugged in"
        value={fleet.pluggedIn !== null ? Math.round(fleet.pluggedIn).toLocaleString("en-US") : "—"}
        sub="Σ n_vehicles × availability"
        title={fleet.pluggedIn === null ? LOADING : undefined}
      />
      <Stat
        label="V2G available"
        value={fleet.v2gAvailable !== null ? Math.round(fleet.v2gAvailable).toLocaleString("en-US") : "—"}
        sub={fleet.v2gAvailableKwh !== null ? formatMw(fleet.v2gAvailableKwh) + "h" : "MWh loading"}
        title={fleet.v2gAvailable === null ? LOADING : undefined}
      />
      <Stat
        label="Discharging now"
        value={fleet.discharging.toLocaleString("en-US")}
        sub={formatKw(fleet.dischargingKw)}
      />
      <Stat
        label="Buses at depot"
        value={fleet.busesAtDepot !== null ? Math.round(fleet.busesAtDepot).toLocaleString("en-US") : "—"}
        sub="bus + van, plugged in"
        title={fleet.busesAtDepot === null ? LOADING : undefined}
      />
      <Stat
        label="Gensets"
        value={`${gensets.onCount} on`}
        sub={`${formatMw(gensets.onKw)} · fuel med ${formatHours(gensets.fuelMedianHours)} · min ${formatHours(gensets.fuelMinHours)}`}
      />
      <Stat label="Grid import + PV" value={formatMw(gridImportKw)} sub={`${formatMw(pvKw)} PV`} />
      <Stat
        label="Essential served"
        value={`${formatMw(essential.servedKw)} / ${formatMw(essential.totalKw)}`}
        sub={formatPercent(essentialPct, 1)}
      />
    </div>
  );
}
