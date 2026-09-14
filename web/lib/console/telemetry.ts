import type { components } from "@/lib/api/types";
import type { TickRecord } from "@/lib/store/ringBuffer";
import { formatKv, formatAmps, formatHz, formatPercent, puToKv } from "@/lib/format";

type PowerflowResult = components["schemas"]["PowerflowResult"];

/** A cell's bus hangs off the 20 kV MV feeder ring (`powerflow/network.py`'s `mv-ring-*` lines) —
 * S6 fix round item 6. Only a site reads its host cell's bus stepped down to LV. Exported so the
 * "Power flow" bottom tab's district min/max rollup can convert the same way (also item 6's "no
 * p.u. anywhere" rule). */
export const MV_NOMINAL_KV = 20.0;
const LV_NOMINAL_KV = 0.4;
const NOMINAL_HZ = 50.0;
/** No per-site/per-feeder power factor is modelled anywhere in the engine — a flat, documented
 * assumption for converting served kW to an indicative current, same convention as the flow-width
 * and owner-reserve-SoC approximations elsewhere in `lib/`. */
const ASSUMED_POWER_FACTOR = 0.98;
const SQRT_3 = Math.sqrt(3);

export interface TelemetryRow {
  label: string;
  value: string;
  note?: string;
}

function servedKwForCell(cellId: string, tick: TickRecord | undefined): number {
  if (!tick) return 0;
  return tick.cells
    .filter((c) => c.cell_id === cellId)
    .reduce((s, c) => s + c.essential_served_kw + c.comfort_served_kw, 0);
}

/** No "p.u." anywhere in the UI (design rule) — shown as the converted kV plus the deviation from
 * nominal, e.g. "19.8 kV (-1.2 %)". */
export function formatKvDeviation(pu: number, nominalKv: number): string {
  const kv = puToKv(pu, nominalKv);
  const deviationPct = (pu - 1) * 100;
  const sign = deviationPct >= 0 ? "+" : "";
  return `${formatKv(kv)} (${sign}${deviationPct.toFixed(1)} %)`;
}

function voltageRow(pu: number | undefined, nominalKv: number, note?: string): TelemetryRow {
  if (pu === undefined) return { label: "Voltage", value: "—", note: "no powerflow data for this tick" };
  return { label: "Voltage", value: formatKvDeviation(pu, nominalKv), note };
}

function currentRow(servedKw: number, pu: number | undefined, nominalKv: number): TelemetryRow {
  if (pu === undefined || servedKw <= 0) return { label: "Current", value: "—" };
  const kv = puToKv(pu, nominalKv);
  const amps = (servedKw * 1000) / (SQRT_3 * kv * 1000 * ASSUMED_POWER_FACTOR);
  return { label: "Current", value: formatAmps(amps), note: `indicative — assumes PF ${ASSUMED_POWER_FACTOR}` };
}

function frequencyRow(energised: boolean): TelemetryRow {
  return { label: "Frequency", value: formatHz(NOMINAL_HZ), note: energised ? undefined : "grid-forming — no frequency-deviation model" };
}

function powerFactorRow(): TelemetryRow {
  return { label: "Power factor", value: ASSUMED_POWER_FACTOR.toFixed(2), note: "assumed — not modelled per-asset" };
}

/** Telemetry rows for one cell: voltage/current/frequency/PF, converted from the powerflow endpoint's
 * per-unit voltage at the cell's MV (20 kV) bus. */
export function cellTelemetryRows(cellId: string, tick: TickRecord | undefined, powerflow: PowerflowResult | null | undefined, energised: boolean): TelemetryRow[] {
  const pu = powerflow?.bus_voltages_pu?.[cellId];
  const servedKw = servedKwForCell(cellId, tick);
  return [voltageRow(pu, MV_NOMINAL_KV), currentRow(servedKw, pu, MV_NOMINAL_KV), frequencyRow(energised), powerFactorRow()];
}

/** A site has no telemetry of its own in this API — it reads its host cell's bus, stepped down to
 * its own LV (0.4 kV) service voltage rather than the cell's MV figure. */
export function siteTelemetryRows(hostCellId: string, tick: TickRecord | undefined, powerflow: PowerflowResult | null | undefined, energised: boolean): TelemetryRow[] {
  const pu = powerflow?.bus_voltages_pu?.[hostCellId];
  const servedKw = servedKwForCell(hostCellId, tick);
  const hostNote = `from host cell ${hostCellId}`;
  const withHostNote = (row: TelemetryRow): TelemetryRow => ({ ...row, note: row.note ? `${row.note} · ${hostNote}` : hostNote });
  return [
    withHostNote(voltageRow(pu, LV_NOMINAL_KV)),
    withHostNote(currentRow(servedKw, pu, LV_NOMINAL_KV)),
    withHostNote(frequencyRow(energised)),
    withHostNote(powerFactorRow()),
  ];
}

/**
 * A feeder tie has no telemetry of its own either: `docs/API.md`'s "Known limitations" is explicit
 * that pandapower's MV/LV rings are a synthetic sanity network built from district membership, not
 * the engine's real `FeederEdge` graph — there is no reliable way to join one specific (a, b) tie to
 * one pandapower line. Shown instead: both endpoint cells' bus voltages, so the drawer isn't empty.
 */
export function feederTelemetryRows(a: string, b: string, powerflow: PowerflowResult | null | undefined): TelemetryRow[] {
  const puA = powerflow?.bus_voltages_pu?.[a];
  const puB = powerflow?.bus_voltages_pu?.[b];
  return [
    { ...voltageRow(puA, MV_NOMINAL_KV), label: `${a} voltage` },
    { ...voltageRow(puB, MV_NOMINAL_KV), label: `${b} voltage` },
    { label: "Line loading", value: "—", note: "pandapower models district MV rings, not this feeder graph — no per-edge figure exists" },
  ];
}

export interface LineLoadingRow {
  name: string;
  loadingPct: number;
  violated: boolean;
}

/** "Feeders · pandapower" bottom tab: every in-service line's loading, sorted worst-first. */
export function lineLoadingRows(powerflow: PowerflowResult | null | undefined): LineLoadingRow[] {
  const loadings = powerflow?.line_loadings_pct ?? {};
  return Object.entries(loadings)
    .map(([name, loadingPct]) => ({ name, loadingPct, violated: loadingPct > 100 }))
    .sort((a, b) => b.loadingPct - a.loadingPct);
}

export function formatLoadingPct(pct: number): string {
  return formatPercent(pct / 100, 1);
}
