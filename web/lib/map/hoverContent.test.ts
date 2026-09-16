import { describe, expect, it } from "vitest";
import { hoverContentFor } from "./hoverContent";
import type { components } from "@/lib/api/types";
import type { TickRecord } from "@/lib/store/ringBuffer";

type Cell = components["schemas"]["Cell"];
type Site = components["schemas"]["Site"];

const cell: Cell = {
  id: "c1",
  district_id: "d1",
  group_id: "1.1",
  polygon: {},
  centroid_lon: 24.7,
  centroid_lat: 59.4,
  population_estimate: 4200,
  breaker_closed: true,
  energised: true,
};

const site: Site = {
  id: "s1",
  name: "Põhja-Eesti Regionaalhaigla",
  tier: "T0",
  kind: "hospital",
  lat: 59.4,
  lon: 24.7,
  cell_id: "c1",
  backup_genset_kw: 1800,
  backup_fuel_hours: 26,
  opaque: false,
};

function ctx(overrides: Partial<{ tick: TickRecord }> = {}) {
  return {
    cellsById: new Map([["c1", cell]]),
    sitesById: new Map([["s1", site]]),
    tick: overrides.tick,
    cellState: { c1: "islanded" as const },
  };
}

describe("hoverContentFor", () => {
  it("returns null when there is no picked object", () => {
    expect(hoverContentFor("cells", undefined, ctx())).toBeNull();
  });

  it("builds cell hover content with population and state", () => {
    const content = hoverContentFor("cells", { properties: { id: "c1" } }, ctx());
    expect(content?.title).toBe("c1");
    expect(content?.rows[0]).toContain("4,200");
    expect(content?.rows.at(-1)).toContain("Islanded");
  });

  it("returns null for a cell id that isn't in cellsById", () => {
    expect(hoverContentFor("cells", { properties: { id: "unknown" } }, ctx())).toBeNull();
  });

  it("builds site hover content from the sites icon layer, looked up by id", () => {
    const content = hoverContentFor("sites-icons", { id: "s1", lon: 24.7, lat: 59.4 }, ctx());
    expect(content?.title).toBe("Põhja-Eesti Regionaalhaigla");
    expect(content?.tier).toBe("T0");
    expect(content?.rows.some((r) => r.includes("1,800") || r.includes("1800"))).toBe(true);
  });

  it("builds fixed-marker hover content from a prefixed id without a sites lookup", () => {
    const content = hoverContentFor("fixed-markers", { id: "grid-Kesklinn", lon: 24.76, lat: 59.43 }, ctx());
    expect(content?.title).toContain("Kesklinn");
  });

  it("builds a welfare hover card with per-kind counts (fix round 2 item 2)", () => {
    const content = hoverContentFor(
      "welfare",
      { cellId: "c1", needHelp: 2, ok: 1, outage: 0, volunteerEv: 1, total: 4 },
      ctx(),
    );
    expect(content?.title).toContain("c1");
    expect(content?.rows).toEqual(["Need help 2", "Outage 0", "OK 1", "Volunteer EV 1"]);
  });
});
