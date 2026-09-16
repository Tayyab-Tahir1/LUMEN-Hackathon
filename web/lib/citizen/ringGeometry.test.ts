import { describe, expect, it } from "vitest";
import { ringArcs } from "./ringGeometry";

describe("ringArcs", () => {
  it("produces one arc per segment large enough to clear the gap", () => {
    const arcs = ringArcs(50, 50, 40, [
      { key: "a", fraction: 0.5, color: "#000" },
      { key: "b", fraction: 0.5, color: "#111" },
    ]);
    expect(arcs).toHaveLength(2);
    expect(arcs[0].key).toBe("a");
    expect(arcs[0].path).toMatch(/^M /);
  });

  it("skips segments too small to clear the surface gap", () => {
    const arcs = ringArcs(50, 50, 40, [
      { key: "a", fraction: 0.001, color: "#000" },
      { key: "b", fraction: 0.999, color: "#111" },
    ]);
    expect(arcs.map((a) => a.key)).toEqual(["b"]);
  });

  it("does not rescale when fractions undersum to 1", () => {
    const arcs = ringArcs(50, 50, 40, [{ key: "a", fraction: 0.3, color: "#000" }]);
    expect(arcs).toHaveLength(1);
  });

  it("clamps negative fractions to zero sweep instead of drawing backwards", () => {
    const arcs = ringArcs(50, 50, 40, [{ key: "a", fraction: -0.2, color: "#000" }]);
    expect(arcs).toHaveLength(0);
  });
});
