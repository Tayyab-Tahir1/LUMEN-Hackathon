/**
 * JS-side mirror of web/styles/tokens.css, for contexts that need numeric colour (deck.gl layers,
 * canvas, echarts) rather than a CSS custom property. Keep values identical to tokens.css — these are
 * not a second design decision, just the same hex values in a form deck.gl/echarts can consume.
 */

export type Tier = "T0D" | "T0" | "T1" | "T2" | "T3" | "T4";
export type CellState = "islanded" | "islanded_partial" | "dark" | "forced_off";
export type RiskState = "normal" | "watch" | "warning" | "readiness" | "emergency" | "restoration";

export const TIER_ORDER: Tier[] = ["T0D", "T0", "T1", "T2", "T3", "T4"];

export const TIER_COLOR: Record<Tier, string> = {
  T0D: "#d55181",
  T0: "#3987e5",
  T1: "#d95926",
  T2: "#199e70",
  T3: "#9085e9",
  T4: "#c98500",
};

export const STATUS_COLOR = {
  good: "#2fa84f",
  warn: "#fab219",
  serious: "#ec835a",
  crit: "#e0474a",
} as const;

export const CITY_STATE_COLOR: Record<RiskState, string> = {
  normal: "#8ad6ea",
  watch: "#fab219",
  warning: "#ec835a",
  emergency: "#e0474a",
  readiness: "#fab219",
  restoration: "#2fa84f",
};

export const MAP_COLOR = {
  islandFill: "#1d7d6b",
  islandFillAlpha: 0.38,
  /** A member cell whose essential load is still being shed (insufficient DER): same island green
   * stroke, dimmer fill — never plain "dark" (S5 final-round item 1: fill must cover an island's
   * whole member set, matching what islandFlows.ts already draws ties across). */
  islandFillAlphaPartial: 0.18,
  islandStroke: "#3fc2a8",
  rotationFill: "#8a8a2a",
  rotationFillAlpha: 0.28,
  rotationStroke: "#a9a93c",
  darkFill: "#0d1117",
  darkFillAlpha: 0.45,
  darkStroke: "#334155",
  districtDashed: "#3a4657",
  feederFlow: "#8ad6ea",
  selected: "#ffffff",
} as const;

export const SOURCE_COLOR = {
  privateEv: "#8ad6ea",
  buses: "#4db5d6",
  taxi: "#2492b5",
  batteries: "#186f8c",
  gensets: "#124f66",
  pv: "#e3c766",
} as const;

export function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "");
  const r = parseInt(clean.substring(0, 2), 16);
  const g = parseInt(clean.substring(2, 4), 16);
  const b = parseInt(clean.substring(4, 6), 16);
  return [r, g, b];
}

export function hexToRgba(hex: string, alpha: number): [number, number, number, number] {
  const [r, g, b] = hexToRgb(hex);
  return [r, g, b, Math.round(alpha * 255)];
}

/** Cell fill for the emergency-mode map: island / rotation-on / dark, per docs/design/README.md. */
export function cellFillForState(state: CellState): { hex: string; alpha: number; stroke: string } {
  switch (state) {
    case "islanded":
      return { hex: MAP_COLOR.islandFill, alpha: MAP_COLOR.islandFillAlpha, stroke: MAP_COLOR.islandStroke };
    case "islanded_partial":
      return { hex: MAP_COLOR.islandFill, alpha: MAP_COLOR.islandFillAlphaPartial, stroke: MAP_COLOR.islandStroke };
    case "forced_off":
      return { hex: MAP_COLOR.rotationFill, alpha: MAP_COLOR.rotationFillAlpha, stroke: MAP_COLOR.rotationStroke };
    case "dark":
    default:
      return { hex: MAP_COLOR.darkFill, alpha: MAP_COLOR.darkFillAlpha, stroke: MAP_COLOR.darkStroke };
  }
}

/** Normal-mode V2G availability ramp: light->dark cyan, opacity 0.08-0.50 per docs/design/README.md. */
export function v2gAvailabilityAlpha(fraction: number): number {
  const clamped = Math.max(0, Math.min(1, fraction));
  return 0.08 + 0.42 * clamped;
}
