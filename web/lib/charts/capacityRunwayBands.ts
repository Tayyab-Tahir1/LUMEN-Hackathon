export interface CapacityRunwayPoint {
  hour: number;
  totalAvailableMw: number;
  essentialDemandMw: number;
}

export interface ShortfallBand {
  /** Invisible stack base = totalAvailableMw (so the visible band starts at the available line, not 0). */
  floor: number[];
  /** Stacked on top of `floor`: max(0, essential - available) — zero wherever there's no shortfall. */
  gap: number[];
}

/**
 * Two ECharts-stackable series that shade ONLY the band between the available and essential-demand
 * lines where essential > available — not the whole area under the available line. Fixes the S5 fix
 * brief's item 10: the old single `shortfall` series plotted `available` itself, painting the entire
 * area under supply orange whenever a shortfall existed anywhere in the horizon.
 */
export function shortfallBand(points: CapacityRunwayPoint[]): ShortfallBand {
  const floor = points.map((p) => p.totalAvailableMw);
  const gap = points.map((p) => Math.max(0, p.essentialDemandMw - p.totalAvailableMw));
  return { floor, gap };
}
