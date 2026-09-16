import { describe, expect, it } from "vitest";
import { EV_MODELS, searchEvModels } from "./evModels";

describe("EV_MODELS", () => {
  it("has at least 25 entries", () => {
    expect(EV_MODELS.length).toBeGreaterThanOrEqual(25);
  });

  it("gives every entry a non-empty, unique id", () => {
    const ids = EV_MODELS.map((ev) => ev.id);
    expect(ids.every((id) => id.trim() !== "")).toBe(true);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("searchEvModels", () => {
  it("finds the Hyundai Ioniq 5 by a partial, lowercase query", () => {
    const results = searchEvModels("ioniq");
    expect(results.some((ev) => ev.make === "Hyundai" && ev.model === "Ioniq 5")).toBe(true);
  });

  it("is case-insensitive", () => {
    const lower = searchEvModels("tesla");
    const upper = searchEvModels("TESLA");
    expect(upper).toEqual(lower);
    expect(lower.length).toBeGreaterThan(0);
  });

  it("returns all models for an empty query, in declared order", () => {
    expect(searchEvModels("")).toEqual(EV_MODELS);
  });
});
