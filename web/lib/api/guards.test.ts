import { describe, expect, it } from "vitest";
import { asNumberRecord } from "./guards";

describe("asNumberRecord", () => {
  it("keeps only finite-number values", () => {
    expect(asNumberRecord({ a: 1, b: "x", c: Infinity, d: null, e: 2.5 })).toEqual({ a: 1, e: 2.5 });
  });

  it("returns {} for non-object input", () => {
    expect(asNumberRecord(null)).toEqual({});
    expect(asNumberRecord(undefined)).toEqual({});
    expect(asNumberRecord("hi")).toEqual({});
    expect(asNumberRecord(42)).toEqual({});
  });

  it("returns {} for an empty object", () => {
    expect(asNumberRecord({})).toEqual({});
  });
});
