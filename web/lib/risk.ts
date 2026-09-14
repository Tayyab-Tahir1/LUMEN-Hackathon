import type { RiskState } from "./colors";
import type { MapMode } from "./map/mapLayers";

/** Ordinal → RiskState, per sim/lumen_sim/risk/state_machine.py's RiskState enum order. */
const RISK_STATE_BY_ORDINAL: RiskState[] = ["normal", "watch", "warning", "readiness", "emergency", "restoration"];

export function riskStateFromOrdinal(ordinal: number | undefined): RiskState {
  return RISK_STATE_BY_ORDINAL[ordinal ?? 0] ?? "normal";
}

/** Mode switches by risk state: Normal/Watch/Restoration → normal layout, Warning and above → emergency. */
export function modeForRiskState(state: RiskState): MapMode {
  return state === "warning" || state === "readiness" || state === "emergency" ? "emergency" : "normal";
}

export function riskStateLabel(state: RiskState, sinceLabel?: string): string {
  const upper = state.toUpperCase();
  return sinceLabel ? `${upper} · ${sinceLabel}` : upper;
}
