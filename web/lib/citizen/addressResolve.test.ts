import { describe, expect, it } from "vitest";
import type { components } from "@/lib/api/types";
import { listDistricts, resolveAddress, searchDistricts } from "./addressResolve";

type City = components["schemas"]["City"];
type Cell = components["schemas"]["Cell"];
type District = components["schemas"]["District"];

function makeCell(id: string, districtId: string, groupId: string): Cell {
  return {
    id,
    district_id: districtId,
    group_id: groupId,
    polygon: {},
    centroid_lat: 59.4,
    centroid_lon: 24.75,
    population_estimate: 1000,
    breaker_closed: true,
    energised: true,
  };
}

function makeDistrict(id: string, name: string, cellIds: string[]): District {
  return { id, name, polygon: null, cell_ids: cellIds };
}

function makeCity(): City {
  const kesklinn = makeDistrict("d-kesklinn", "Kesklinn", ["c-3", "c-1", "c-2"]);
  const lasnamae = makeDistrict("d-lasnamae", "Lasnamäe", ["c-9"]);
  const pirita = makeDistrict("d-pirita", "Pirita", []);

  return {
    id: "tallinn",
    name: "Tallinn",
    bbox: [24.5, 59.3, 24.9, 59.5],
    districts: [kesklinn, lasnamae, pirita],
    cells: [
      makeCell("c-1", "d-kesklinn", "1.1"),
      makeCell("c-2", "d-kesklinn", "1.2"),
      makeCell("c-3", "d-kesklinn", "2.1"),
      makeCell("c-9", "d-lasnamae", "3.1"),
    ],
    sites: [],
    edges: [],
  };
}

describe("listDistricts", () => {
  it("returns one entry per district, sorted by name", () => {
    const districts = listDistricts(makeCity());
    expect(districts.map((d) => d.name)).toEqual(["Kesklinn", "Lasnamäe", "Pirita"]);
  });
});

describe("searchDistricts", () => {
  it("filters case-insensitively on name", () => {
    const results = searchDistricts(makeCity(), "lasna");
    expect(results).toEqual([{ id: "d-lasnamae", name: "Lasnamäe" }]);
  });

  it("returns listDistricts(city) for an empty query", () => {
    const city = makeCity();
    expect(searchDistricts(city, "")).toEqual(listDistricts(city));
  });
});

describe("resolveAddress", () => {
  it("is deterministic across repeated calls", () => {
    const city = makeCity();
    const first = resolveAddress(city, "d-kesklinn", "Pikk tn 12");
    const second = resolveAddress(city, "d-kesklinn", "Pikk tn 12");
    expect(first).toEqual(second);
  });

  it("returns a cell that belongs to the requested district", () => {
    const city = makeCity();
    const resolved = resolveAddress(city, "d-kesklinn", "Vabaduse valjak 1");
    expect(resolved).not.toBeNull();
    expect(["c-1", "c-2", "c-3"]).toContain(resolved?.cellId);
    expect(resolved?.districtId).toBe("d-kesklinn");
    expect(resolved?.districtName).toBe("Kesklinn");
  });

  it("is case- and whitespace-insensitive on the address text", () => {
    const city = makeCity();
    const a = resolveAddress(city, "d-kesklinn", "  Pikk TN 12  ");
    const b = resolveAddress(city, "d-kesklinn", "pikk tn 12");
    expect(a).toEqual(b);
  });

  it("returns null for an unknown district id", () => {
    expect(resolveAddress(makeCity(), "d-nonexistent", "Pikk tn 12")).toBeNull();
  });

  it("returns null for a district with zero cells", () => {
    expect(resolveAddress(makeCity(), "d-pirita", "Rummu tee 8")).toBeNull();
  });
});
