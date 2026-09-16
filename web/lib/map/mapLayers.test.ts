import { describe, expect, it } from "vitest";
import { buildWelfareLayer, WELFARE_MARKER_MAX_PX, WELFARE_MARKER_MIN_PX, WELFARE_MARKER_PER_COUNT_PX } from "./mapLayers";
import type { components } from "@/lib/api/types";

type Cell = components["schemas"]["Cell"];
type WelfareResponse = components["schemas"]["WelfareResponse"];

function cell(id: string): Cell {
  return {
    id,
    district_id: "d1",
    group_id: "1.1",
    polygon: {},
    centroid_lon: 24.7,
    centroid_lat: 59.4,
    population_estimate: 1000,
    breaker_closed: true,
    energised: true,
  };
}

const cellsById = new Map([
  ["c1", cell("c1")],
  ["c2", cell("c2")],
  ["c3", cell("c3")],
]);

describe("buildWelfareLayer (S7 fix round 2, item 2)", () => {
  it("returns null when welfare is undefined or has no non-zero cells", () => {
    expect(buildWelfareLayer(cellsById, undefined)).toBeNull();
    const empty: WelfareResponse = { run_id: "r1", counts_by_cell: [], need_help: [], volunteer_evs: [] };
    expect(buildWelfareLayer(cellsById, empty)).toBeNull();
  });

  it("drops cells with an unknown id and cells whose counts are all zero", () => {
    const welfare: WelfareResponse = {
      run_id: "r1",
      counts_by_cell: [
        { cell_id: "c1", ok: 0, need_help: 0, outage: 0, volunteer_ev: 0 },
        { cell_id: "unknown-cell", ok: 1, need_help: 0, outage: 0, volunteer_ev: 0 },
        { cell_id: "c2", ok: 1, need_help: 0, outage: 0, volunteer_ev: 0 },
      ],
      need_help: [],
      volunteer_evs: [],
    };
    const [dots] = buildWelfareLayer(cellsById, welfare)!;
    expect((dots.props.data as unknown[]).length).toBe(1);
  });

  it("sizes the radius as min + per-count*total, capped at the max", () => {
    const welfare: WelfareResponse = {
      run_id: "r1",
      counts_by_cell: [
        { cell_id: "c1", ok: 1, need_help: 0, outage: 0, volunteer_ev: 0 }, // total 1
        { cell_id: "c2", ok: 0, need_help: 20, outage: 0, volunteer_ev: 0 }, // total 20 -> capped
      ],
      need_help: [],
      volunteer_evs: [],
    };
    const [dots] = buildWelfareLayer(cellsById, welfare)!;
    const data = dots.props.data as { cellId: string; radiusPx: number }[];
    const getRadius = dots.props.getRadius as (d: { radiusPx: number }) => number;
    const c1 = data.find((d) => d.cellId === "c1")!;
    const c2 = data.find((d) => d.cellId === "c2")!;
    expect(getRadius(c1)).toBe(WELFARE_MARKER_MIN_PX + WELFARE_MARKER_PER_COUNT_PX * 1);
    expect(getRadius(c2)).toBe(WELFARE_MARKER_MAX_PX);
  });

  it("renders need-help as a transparent-fill ring and outage/ok as filled dots", () => {
    const welfare: WelfareResponse = {
      run_id: "r1",
      counts_by_cell: [
        { cell_id: "c1", ok: 0, need_help: 1, outage: 0, volunteer_ev: 0 },
        { cell_id: "c2", ok: 0, need_help: 0, outage: 1, volunteer_ev: 0 },
        { cell_id: "c3", ok: 1, need_help: 0, outage: 0, volunteer_ev: 0 },
      ],
      need_help: [],
      volunteer_evs: [],
    };
    const [dots] = buildWelfareLayer(cellsById, welfare)!;
    const data = dots.props.data as { cellId: string; needHelp: number; outage: number }[];
    const getFillColor = dots.props.getFillColor as unknown as (d: (typeof data)[number]) => number[];
    const needHelpRow = data.find((d) => d.cellId === "c1")!;
    const outageRow = data.find((d) => d.cellId === "c2")!;
    const okRow = data.find((d) => d.cellId === "c3")!;
    expect(getFillColor(needHelpRow)[3]).toBe(0); // transparent fill -> ring
    expect(getFillColor(outageRow)[3]).toBeGreaterThan(0);
    expect(getFillColor(okRow)[3]).toBeGreaterThan(0);
  });

  it("draws the total count as a text label", () => {
    const welfare: WelfareResponse = {
      run_id: "r1",
      counts_by_cell: [{ cell_id: "c1", ok: 2, need_help: 1, outage: 0, volunteer_ev: 0 }],
      need_help: [],
      volunteer_evs: [],
    };
    const [, counts] = buildWelfareLayer(cellsById, welfare)!;
    const data = counts.props.data as { total: number }[];
    const getText = counts.props.getText as (d: (typeof data)[number]) => string;
    expect(getText(data[0])).toBe("3");
  });
});
