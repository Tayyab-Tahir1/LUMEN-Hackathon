"use client";

import ReactECharts from "echarts-for-react";
import { TIER_COLOR, TIER_ORDER } from "@/lib/colors";

// Canvas text can't resolve CSS custom properties (echarts renders to <canvas>, not the DOM) — see
// the identical fix in CapacityRunwayChart.tsx.
const MONO_FONT_STACK = '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';

export interface SurvivalRunwayRow {
  tier: (typeof TIER_ORDER)[number];
  lumenHours: number;
  baselineHours: number;
  maxHours: number;
  note?: string;
  /** True when `lumenHours`/`note` is a live lower bound ("≥ N h" — not yet breached), not a settled
   * breach hour. Rendered in INK3 to read as "still counting" rather than a final number. */
  isLowerBound?: boolean;
}

interface SurvivalRunwayChartProps {
  rows: SurvivalRunwayRow[];
  horizonHours: number;
}

/** One bar per tier, Lumen vs site-local baseline (thin outline) — per docs/design/README.md "Charts" rules. */
export function SurvivalRunwayChart({ rows, horizonHours }: SurvivalRunwayChartProps) {
  const categories = rows.map((r) => r.tier);

  const option = {
    animation: false,
    grid: { left: 34, right: 90, top: 6, bottom: 20 },
    xAxis: {
      type: "value",
      max: horizonHours,
      axisLine: { lineStyle: { color: "#273040" } },
      axisLabel: { color: "#7c8797", fontSize: 9, fontFamily: MONO_FONT_STACK },
      splitLine: { lineStyle: { color: "#1b222b" } },
    },
    yAxis: {
      type: "category",
      data: categories,
      inverse: true,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: "#9aa6b6", fontSize: 10, fontFamily: MONO_FONT_STACK },
    },
    tooltip: {
      trigger: "item",
      backgroundColor: "#151a21",
      borderColor: "#324056",
      textStyle: { color: "#e6eaf0", fontSize: 11 },
    },
    series: [
      {
        name: "Site-local baseline",
        type: "bar",
        data: rows.map((r) => r.baselineHours),
        barWidth: 10,
        itemStyle: { color: "transparent", borderColor: "#7c8797", borderWidth: 1, borderRadius: 2 },
        z: 1,
      },
      {
        name: "Lumen",
        type: "bar",
        data: rows.map((r) => r.lumenHours),
        barWidth: 10,
        barGap: "-100%",
        itemStyle: {
          color: (params: { dataIndex: number }) => TIER_COLOR[rows[params.dataIndex].tier],
          borderRadius: 2,
        },
        label: {
          show: true,
          position: "right",
          formatter: (params: { dataIndex: number }) => {
            const r = rows[params.dataIndex];
            return r.note ?? `${Math.round(r.lumenHours)} h vs ${Math.round(r.baselineHours)} h`;
          },
          color: (params: { dataIndex: number }) => (rows[params.dataIndex].isLowerBound ? "#7c8797" : "#9aa6b6"),
          fontFamily: MONO_FONT_STACK,
          fontSize: 10.5,
        },
        z: 2,
      },
    ],
  };

  return <ReactECharts option={option} style={{ height: 24 * rows.length + 40 }} notMerge />;
}
