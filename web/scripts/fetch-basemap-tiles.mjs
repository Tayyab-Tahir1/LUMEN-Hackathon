#!/usr/bin/env node
/**
 * Populates `public/basemap/{z}/{x}/{y}.png` for the Tallinn extent (docs/design/README.md's map
 * decision: Esri World Dark Gray Base, keyless) at zoom 10-13 — the S5 carryover item flagged in
 * `lib/map/basemap.ts`'s `OFFLINE_ESRI_DARK_GRAY_STYLE` docstring as "wired up but not populated".
 * Run once, offline: `node scripts/fetch-basemap-tiles.mjs`.
 */
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT_DIR = join(__dirname, "..", "public", "basemap");

// (min_lon, min_lat, max_lon, max_lat) — CITY_BBOXES["tallinn"] in sim/lumen_sim/data/overpass.py.
const BBOX = { west: 24.55, south: 59.35, east: 24.95, north: 59.5 };
const MIN_ZOOM = 10;
const MAX_ZOOM = 13;
const TILE_URL = (z, x, y) => `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/${z}/${y}/${x}`;

function lonToTileX(lon, z) {
  return Math.floor(((lon + 180) / 360) * 2 ** z);
}
function latToTileY(lat, z) {
  const rad = (lat * Math.PI) / 180;
  return Math.floor(((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * 2 ** z);
}

async function fetchTile(z, x, y) {
  const res = await fetch(TILE_URL(z, x, y));
  if (!res.ok) throw new Error(`HTTP ${res.status} for z${z}/${x}/${y}`);
  return Buffer.from(await res.arrayBuffer());
}

async function main() {
  let fetched = 0;
  let failed = 0;
  for (let z = MIN_ZOOM; z <= MAX_ZOOM; z++) {
    const xMin = lonToTileX(BBOX.west, z);
    const xMax = lonToTileX(BBOX.east, z);
    const yMin = latToTileY(BBOX.north, z);
    const yMax = latToTileY(BBOX.south, z);
    for (let x = xMin; x <= xMax; x++) {
      for (let y = yMin; y <= yMax; y++) {
        const dir = join(OUT_DIR, String(z), String(x));
        const path = join(dir, `${y}.png`);
        try {
          const bytes = await fetchTile(z, x, y);
          await mkdir(dir, { recursive: true });
          await writeFile(path, bytes);
          fetched++;
        } catch (err) {
          failed++;
          console.error(`skip z${z}/${x}/${y}: ${err.message}`);
        }
      }
    }
    console.log(`zoom ${z} done`);
  }
  console.log(`fetched ${fetched} tiles, ${failed} failed`);
  if (failed > 0) process.exitCode = 1;
}

main();
