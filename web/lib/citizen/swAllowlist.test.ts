import { describe, expect, it } from "vitest";
import { isAllowlistedApiPath } from "./swAllowlist";

describe("isAllowlistedApiPath", () => {
  it("allows consumer persona lookups", () => {
    expect(isAllowlistedApiPath("/consumers/ev_owner_lasnamae")).toBe(true);
  });

  it("allows the tallinn city lookup", () => {
    expect(isAllowlistedApiPath("/cities/tallinn")).toBe(true);
  });

  it("allows the alerts inbox", () => {
    expect(isAllowlistedApiPath("/alerts")).toBe(true);
  });

  it("never allows run polling, even nested under an allowlisted-looking prefix", () => {
    expect(isAllowlistedApiPath("/runs/abc-123")).toBe(false);
    expect(isAllowlistedApiPath("/runs/abc-123/ticks/4")).toBe(false);
  });

  it("rejects paths not on the allowlist", () => {
    expect(isAllowlistedApiPath("/depots/tallinn")).toBe(false);
    expect(isAllowlistedApiPath("/citizen/profiles")).toBe(false);
    expect(isAllowlistedApiPath("/weather/tallinn")).toBe(false);
  });

  it("rejects a different city than the one the console tracks", () => {
    expect(isAllowlistedApiPath("/cities/riga")).toBe(false);
  });
});
