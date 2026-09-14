/**
 * Weather raster: inverse-distance-weighted (IDW) interpolation of the Open-Meteo grid-point series
 * (`GET /weather/{city}` — a handful of lat/lon points, each a 72 h hourly temperature series) into a
 * regular grid, rendered as a deck.gl `BitmapLayer` (docs/briefs/S6-lumen-web.md item 3: "a deck.gl
 * BitmapLayer IDW raster with the blue→red legend and 72 h scrubber"). The interpolation math here is
 * pure and DOM-free so it's directly testable; only `buildWeatherCanvas` below touches the DOM.
 */

export interface WeatherPoint {
  lon: number;
  lat: number;
  temp: number;
}

const IDW_POWER = 2;
/** A query point closer than this (degrees) to a station just returns that station's own value,
 * avoiding a division blow-up at distance 0. */
const IDW_EPSILON_DEG = 1e-6;

/** Inverse-distance-weighted temperature at one (lon, lat), from the given station points. */
export function idwTemperatureAt(lon: number, lat: number, points: WeatherPoint[]): number {
  let weightedSum = 0;
  let weightSum = 0;
  for (const p of points) {
    const d = Math.hypot(p.lon - lon, p.lat - lat);
    if (d < IDW_EPSILON_DEG) return p.temp;
    const w = 1 / d ** IDW_POWER;
    weightedSum += w * p.temp;
    weightSum += w;
  }
  return weightSum > 0 ? weightedSum / weightSum : NaN;
}

/** A regular `cols` x `rows` grid of IDW temperatures over `bbox` ([west, south, east, north]),
 * row-major, north (max lat) first — matching the row order `BitmapLayer`'s `bounds` expects for an
 * image whose first pixel row is the top of the image. */
export function idwGrid(points: WeatherPoint[], bbox: [number, number, number, number], cols: number, rows: number): Float32Array {
  const [west, south, east, north] = bbox;
  const grid = new Float32Array(cols * rows);
  for (let row = 0; row < rows; row++) {
    const lat = north - (row / Math.max(1, rows - 1)) * (north - south);
    for (let col = 0; col < cols; col++) {
      const lon = west + (col / Math.max(1, cols - 1)) * (east - west);
      grid[row * cols + col] = idwTemperatureAt(lon, lat, points);
    }
  }
  return grid;
}

function clamp01(x: number): number {
  return Math.max(0, Math.min(1, x));
}

/** Blue (cold) -> red (hot) legend colour for one temperature, given the series' own min/max —
 * reuses two already-validated design tokens (T0 blue #3987e5, status-crit red #e0474a) as the two
 * anchors rather than inventing new hues, linearly interpolated in RGB. */
const COLD_RGB: [number, number, number] = [0x39, 0x87, 0xe5];
const HOT_RGB: [number, number, number] = [0xe0, 0x47, 0x4a];

export function temperatureToColor(temp: number, minTemp: number, maxTemp: number): [number, number, number, number] {
  if (Number.isNaN(temp)) return [0, 0, 0, 0];
  const range = maxTemp - minTemp;
  const t = range > 0 ? clamp01((temp - minTemp) / range) : 0.5;
  const r = Math.round(COLD_RGB[0] + (HOT_RGB[0] - COLD_RGB[0]) * t);
  const g = Math.round(COLD_RGB[1] + (HOT_RGB[1] - COLD_RGB[1]) * t);
  const b = Math.round(COLD_RGB[2] + (HOT_RGB[2] - COLD_RGB[2]) * t);
  return [r, g, b, Math.round(255 * 0.55)];
}

/** Renders an IDW grid to an off-screen canvas for `BitmapLayer`'s `image` prop — DOM-only, so not
 * unit-tested directly; `idwGrid`/`temperatureToColor` above carry the tested logic. */
export function buildWeatherCanvas(grid: Float32Array, cols: number, rows: number, minTemp: number, maxTemp: number): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = cols;
  canvas.height = rows;
  const ctx = canvas.getContext("2d")!;
  const imageData = ctx.createImageData(cols, rows);
  for (let i = 0; i < grid.length; i++) {
    const [r, g, b, a] = temperatureToColor(grid[i], minTemp, maxTemp);
    imageData.data[i * 4] = r;
    imageData.data[i * 4 + 1] = g;
    imageData.data[i * 4 + 2] = b;
    imageData.data[i * 4 + 3] = a;
  }
  ctx.putImageData(imageData, 0, 0);
  return canvas;
}
