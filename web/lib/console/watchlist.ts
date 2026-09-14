import type { TickRecord } from "@/lib/store/ringBuffer";

export interface WatchlistRow {
  signalId: string;
  severity: number; // 0-4 ordinal, per lumen_sim.risk.state_machine
}

const SEVERITY_LABEL = ["nominal", "elevated", "watch", "warning", "critical"];

/**
 * Normal-mode Watchlist tab: every `signal:<id>` entry the risk engine reports this tick, per
 * docs/API.md's `TickRecord.risk` shape. The API exposes only a raw severity ordinal per signal, not
 * its display name/numeric value/threshold/lead time — those live in `sim/lumen_sim/risk/precursors.py`
 * and are not (yet) surfaced over the wire, so this renders the signal id and severity only, honestly,
 * rather than fabricating a threshold/lead figure the API doesn't provide.
 */
export function watchlistRowsFromTick(tick: TickRecord | undefined): WatchlistRow[] {
  if (!tick?.risk) return [];
  return Object.entries(tick.risk)
    .filter(([key]) => key.startsWith("signal:"))
    .map(([key, severity]) => ({ signalId: key.slice("signal:".length), severity }))
    .sort((a, b) => b.severity - a.severity);
}

export function severityLabel(severity: number): string {
  return SEVERITY_LABEL[Math.max(0, Math.min(SEVERITY_LABEL.length - 1, Math.round(severity)))];
}
