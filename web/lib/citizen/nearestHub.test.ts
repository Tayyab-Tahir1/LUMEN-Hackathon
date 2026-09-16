import { describe, expect, it } from "vitest";
import { nearestHub } from "./nearestHub";

const city = {
  cells: [{ id: "c1", centroid_lat: 59.43, centroid_lon: 24.75 }],
  sites: [
    { id: "s1", name: "Near hub", kind: "resilience_centre", lat: 59.431, lon: 24.751, cell_id: "c1", opaque: false },
    { id: "s2", name: "Far hub", kind: "community_centre", lat: 59.5, lon: 24.9, cell_id: "c1", opaque: false },
    { id: "s3", name: "Opaque site", kind: "resilience_centre", lat: 59.4301, lon: 24.7501, cell_id: "c1", opaque: true },
    { id: "s4", name: "Hospital", kind: "hospital", lat: 59.4301, lon: 24.7501, cell_id: "c1", opaque: false },
  ],
};

describe("nearestHub", () => {
  it("picks the closest non-opaque hub site", () => {
    const hub = nearestHub(city, "c1");
    expect(hub?.siteId).toBe("s1");
    expect(hub?.distanceM).toBeGreaterThan(0);
    expect(hub?.distanceM).toBeLessThan(500);
    expect(hub?.powered).toBeNull();
  });

  it("returns null for an unknown cell", () => {
    expect(nearestHub(city, "nope")).toBeNull();
  });

  it("returns null when no hub sites exist", () => {
    expect(nearestHub({ cells: city.cells, sites: [] }, "c1")).toBeNull();
  });

  it("ignores a site kind the twin doesn't actually use, like the old literal 'shelter'", () => {
    const cityWithLiteralShelter = {
      cells: city.cells,
      sites: [{ id: "s5", name: "Not a real kind here", kind: "shelter", lat: 59.431, lon: 24.751, cell_id: "c1", opaque: false }],
    };
    expect(nearestHub(cityWithLiteralShelter, "c1")).toBeNull();
  });

  it("prefers the nearest hub known to be powered over a closer unpowered one", () => {
    const isCellPowered = (cellId: string) => cellId !== "c1"; // pretend c1's own hubs are unpowered
    const cityWithPoweredFar = {
      cells: city.cells,
      sites: [
        { id: "s1", name: "Near, unpowered", kind: "resilience_centre", lat: 59.431, lon: 24.751, cell_id: "c1", opaque: false },
        { id: "s2", name: "Far, powered", kind: "resilience_centre", lat: 59.5, lon: 24.9, cell_id: "c2", opaque: false },
      ],
    };
    const hub = nearestHub(cityWithPoweredFar, "c1", isCellPowered);
    expect(hub?.siteId).toBe("s2");
    expect(hub?.powered).toBe(true);
  });

  it("falls back to the nearest hub overall when none are known-powered", () => {
    const isCellPowered = () => false;
    const hub = nearestHub(city, "c1", isCellPowered);
    expect(hub?.siteId).toBe("s1");
    expect(hub?.powered).toBe(false);
  });
});
