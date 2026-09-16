import { describe, expect, it } from "vitest";
import { synthesizeDepotVehicles, type DepotClusterInput } from "./depotVehicles";

const cluster: DepotClusterInput = {
  assetId: "bus-cluster-1",
  cellId: "c1",
  fleetType: "bus",
  nVehicles: 12,
  capacityKwhTotal: 3720,
  chargerKw: 60,
  liveSocFraction: 0.7,
  liveSetpointKw: -60,
};

describe("synthesizeDepotVehicles", () => {
  it("produces one row per vehicle, capped at maxRows", () => {
    expect(synthesizeDepotVehicles(cluster)).toHaveLength(12);
    expect(synthesizeDepotVehicles(cluster, 5)).toHaveLength(5);
  });

  it("is deterministic for the same cluster", () => {
    const a = synthesizeDepotVehicles(cluster);
    const b = synthesizeDepotVehicles(cluster);
    expect(a).toEqual(b);
  });

  it("marks a negative live setpoint as discharging", () => {
    const rows = synthesizeDepotVehicles(cluster);
    expect(rows.some((r) => r.state === "discharging")).toBe(true);
  });

  it("keeps SoC within a sane band", () => {
    for (const row of synthesizeDepotVehicles(cluster)) {
      expect(row.socPct).toBeGreaterThanOrEqual(0);
      expect(row.socPct).toBeLessThanOrEqual(100);
    }
  });

  it("never produces duplicate vehicleIds within a cluster (S7 fix round item 8)", () => {
    const rows = synthesizeDepotVehicles(cluster);
    const ids = rows.map((r) => r.vehicleId);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("never produces duplicate vehicleIds across two different clusters of the same fleet type", () => {
    const otherCluster: DepotClusterInput = { ...cluster, assetId: "bus-cluster-2" };
    const ids = [...synthesizeDepotVehicles(cluster), ...synthesizeDepotVehicles(otherCluster)].map((r) => r.vehicleId);
    expect(new Set(ids).size).toBe(ids.length);
  });
});
