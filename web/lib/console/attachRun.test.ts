import { describe, expect, it } from "vitest";
import { attachRunIdFromSearch, resolveAttachRunParams } from "./attachRun";

describe("attachRunIdFromSearch", () => {
  it("returns null when the run param is absent", () => {
    expect(attachRunIdFromSearch("?city=helsinki&scenario=heatwave")).toBeNull();
  });

  it("returns the run id when present", () => {
    expect(attachRunIdFromSearch("?run=abc-123")).toBe("abc-123");
  });

  it("returns null for an empty or whitespace-only value rather than a broken attach state", () => {
    expect(attachRunIdFromSearch("?run=")).toBeNull();
    expect(attachRunIdFromSearch("?run=%20%20")).toBeNull();
  });

  it("coexists with other params in either order", () => {
    expect(attachRunIdFromSearch("?city=tallinn&run=abc-123&controller=lumen_milp")).toBe("abc-123");
  });
});

describe("resolveAttachRunParams", () => {
  it("carries scenario/controller/n_ticks straight from the run status", () => {
    const result = resolveAttachRunParams(
      "run-1",
      { scenario_id: "tallinn_coldsnap", controller_name: "lumen_milp", city_id: "tallinn", n_ticks: 288 },
      "helsinki",
    );
    expect(result).toEqual({
      runId: "run-1",
      scenarioId: "tallinn_coldsnap",
      controllerName: "lumen_milp",
      cityId: "tallinn",
      nTicks: 288,
    });
  });

  it("falls back to the page's current city when the run predates city_id on the wire", () => {
    const result = resolveAttachRunParams(
      "run-1",
      { scenario_id: "tallinn_coldsnap", controller_name: "lumen_milp", city_id: null, n_ticks: 288 },
      "tallinn",
    );
    expect(result.cityId).toBe("tallinn");
  });
});
