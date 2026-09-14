import { describe, expect, it } from "vitest";
import { idwTemperatureAt, idwGrid, temperatureToColor } from "./weatherRaster";
import type { WeatherPoint } from "./weatherRaster";

const points: WeatherPoint[] = [
  { lon: 24.6, lat: 59.4, temp: -10 },
  { lon: 24.9, lat: 59.5, temp: 0 },
];

describe("idwTemperatureAt", () => {
  it("returns a station's own value exactly at its location", () => {
    expect(idwTemperatureAt(24.6, 59.4, points)).toBe(-10);
  });

  it("interpolates between two stations, closer to the nearer one", () => {
    const midish = idwTemperatureAt(24.65, 59.41, points);
    expect(midish).toBeGreaterThan(-10);
    expect(midish).toBeLessThan(0);
    // Closer to the -10 station than the midpoint would be, so below the -5 average.
    expect(midish).toBeLessThan(-5);
  });

  it("returns NaN with no stations", () => {
    expect(Number.isNaN(idwTemperatureAt(24.7, 59.4, []))).toBe(true);
  });
});

describe("idwGrid", () => {
  it("produces a cols*rows grid with north (max lat) in the first row", () => {
    const grid = idwGrid(points, [24.6, 59.4, 24.9, 59.5], 2, 2);
    expect(grid.length).toBe(4);
    // Row 0 = north edge (lat 59.5), closer to the 0°C station than row 1 (south, lat 59.4).
    expect(grid[0]).toBeGreaterThan(grid[2]);
  });
});

describe("temperatureToColor", () => {
  it("returns the cold anchor at the minimum and the hot anchor at the maximum", () => {
    expect(temperatureToColor(-10, -10, 0).slice(0, 3)).toEqual([0x39, 0x87, 0xe5]);
    expect(temperatureToColor(0, -10, 0).slice(0, 3)).toEqual([0xe0, 0x47, 0x4a]);
  });

  it("returns a transparent pixel for NaN (no data)", () => {
    expect(temperatureToColor(NaN, -10, 0)).toEqual([0, 0, 0, 0]);
  });

  it("handles a zero range without dividing by zero", () => {
    const [r, g, b, a] = temperatureToColor(5, 5, 5);
    expect(Number.isFinite(r)).toBe(true);
    expect(Number.isFinite(g)).toBe(true);
    expect(Number.isFinite(b)).toBe(true);
    expect(a).toBeGreaterThan(0);
  });
});
