"use client";

import ReactECharts from "echarts-for-react";
import { shortfallBand, type CapacityRunwayPoint } from "@/lib/charts/capacityRunwayBands";

export type { CapacityRunwayPoint };

interface CapacityRunwayChartProps {
  points: CapacityRunwayPoint[];
  nowHour: number;
  /** Emergency mode only (S5 round-3 fix item 4) — in normal mode there's no outage for DER to cover,
   * so "essential demand > DER available" isn't a shortfall, it's just the grid doing its normal job;
   * shading the whole chart orange there was actively misleading, not just visually busy. */
  showShortfall: boolean;
}

// Canvas text can't resolve CSS custom properties — echarts renders to <canvas>, not the DOM, so
// `var(--font-mono)` silently falls back to the browser's default sans instead of IBM Plex Mono.
const MONO_FONT_STACK = '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';

/**
 * Total available vs essential demand, ONE axis (MW), shortfall shaded from the hour it opens.
 * Deliberately not a stacked area — per docs/briefs/S5-lumen-web.md addendum. The shaded band is
 * ONLY essential-minus-available (via `shortfallBand`'s invisible floor + visible gap stack), not
 * the whole area under the available line.
 */
export function CapacityRunwayChart({ points, nowHour, showShortfall }: CapacityRunwayChartProps) {
  if (points.length === 0) {
    return (
      <div
        data-testid="capacity-runway-chart"
        data-point-count={0}
        className="flex h-[190px] items-center justify-center text-[10.5px] text-console-ink-3"
      >
        Waiting for the first tick…
      </div>
    );
  }
  return <CapacityRunwayChartInner points={points} nowHour={nowHour} showShortfall={showShortfall} />;
}

function CapacityRunwayChartInner({ points, nowHour, showShortfall }: CapacityRunwayChartProps) {
  const hours = points.map((p) => p.hour);
  const available = points.map((p) => p.totalAvailableMw);
  const essential = points.map((p) => p.essentialDemandMw);
  const { floor, gap } = showShortfall ? shortfallBand(points) : { floor: [], gap: [] };
  // A line with `showSymbol: false` and only one buffered point draws nothing at all (no segment
  // possible with one point, no symbol either) — the empty chart on a normal-mode run just after
  // connect, before more than one tick has streamed in (S5 round-3 fix item 4). Show the point
  // itself until there's enough data for a line to be worth drawing.
  const showSymbol = points.length <= 1;

  const option = {
    animation: false,
    grid: { left: 32, right: 12, top: 20, bottom: 22 },
    xAxis: {
      type: "category",
      data: hours,
      boundaryGap: false,
      axisLine: { lineStyle: { color: "#273040" } },
      axisLabel: { color: "#7c8797", fontSize: 9, fontFamily: MONO_FONT_STACK, interval: 11 },
    },
    yAxis: {
      type: "value",
      name: "MW",
      nameTextStyle: { color: "#7c8797", fontSize: 9 },
      axisLine: { show: false },
      axisLabel: { color: "#7c8797", fontSize: 9, fontFamily: MONO_FONT_STACK },
      splitLine: { lineStyle: { color: "#1b222b" } },
    },
    tooltip: {
      trigger: "axis",
      backgroundColor: "#151a21",
      borderColor: "#324056",
      textStyle: { color: "#e6eaf0", fontSize: 11 },
    },
    series: [
      {
        name: "essential demand",
        type: "line",
        data: essential,
        showSymbol,
        symbolSize: 5,
        itemStyle: { color: "#e6eaf0" },
        lineStyle: { color: "#e6eaf0", width: 1, type: "dashed" },
      },
      {
        name: "total available",
        type: "line",
        data: available,
        showSymbol,
        symbolSize: 5,
        itemStyle: { color: "#8ad6ea" },
        lineStyle: { color: "#8ad6ea", width: 2 },
        areaStyle: { color: "rgba(138,214,234,0.12)" },
      },
      ...(showShortfall
        ? [
            {
              name: "available (shortfall floor)",
              type: "line" as const,
              data: floor,
              showSymbol: false,
              stack: "shortfall",
              lineStyle: { opacity: 0 },
              areaStyle: { opacity: 0 },
              silent: true,
              z: 2,
              tooltip: { show: false },
            },
            {
              name: "shortfall",
              type: "line" as const,
              data: gap,
              showSymbol: false,
              stack: "shortfall",
              lineStyle: { opacity: 0 },
              areaStyle: { color: "rgba(201,98,42,0.35)" },
              z: 3,
            },
          ]
        : []),
      {
        name: "now",
        type: "line",
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: "#9aa6b6", type: "solid", width: 1 },
          label: { formatter: "now", color: "#9aa6b6", fontSize: 9 },
          data: [{ xAxis: hours.findIndex((h) => h >= nowHour) }],
        },
        data: [],
      },
    ],
  };

  return (
    <div data-testid="capacity-runway-chart" data-point-count={points.length}>
      <ReactECharts option={option} style={{ height: 190 }} notMerge />
    </div>
  );
}
