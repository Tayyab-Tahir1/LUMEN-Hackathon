import { beforeEach, describe, expect, it } from "vitest";
import { loadCachedPersona, saveCachedPersona } from "./offlineCache";

beforeEach(() => localStorage.clear());

describe("saveCachedPersona / loadCachedPersona", () => {
  it("round-trips a payload with a saved timestamp", () => {
    saveCachedPersona("ev_owner_lasnamae", { foo: "bar" });
    const cached = loadCachedPersona<{ foo: string }>("ev_owner_lasnamae");
    expect(cached?.payload).toEqual({ foo: "bar" });
    expect(typeof cached?.savedAtIso).toBe("string");
  });

  it("returns null when nothing is cached", () => {
    expect(loadCachedPersona("unknown")).toBeNull();
  });

  it("returns null for corrupted JSON", () => {
    localStorage.setItem("lumen.citizen.persona-cache.x", "not json");
    expect(loadCachedPersona("x")).toBeNull();
  });

  it("returns null when the stored envelope is missing required fields (item 20)", () => {
    localStorage.setItem("lumen.citizen.persona-cache.x", JSON.stringify({ payload: { a: 1 } }));
    expect(loadCachedPersona("x")).toBeNull();
    localStorage.setItem("lumen.citizen.persona-cache.x", JSON.stringify({ savedAtIso: "2026-01-01" }));
    expect(loadCachedPersona("x")).toBeNull();
  });
});
