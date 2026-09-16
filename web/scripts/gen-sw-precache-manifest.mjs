// Walks public/basemap and writes the list of tile URLs the service worker precaches on install
// (docs/briefs/S7-lumen-web.md item 6). Regenerate whenever the cached tile set changes
// (`node scripts/fetch-basemap-tiles.mjs` then this script).
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const __dirname = dirname(fileURLToPath(import.meta.url));
const basemapDir = join(__dirname, "..", "public", "basemap");
const outFile = join(__dirname, "..", "public", "sw-precache-manifest.json");
const swFile = join(__dirname, "..", "public", "sw.js");

function walk(dir, base) {
  const urls = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      urls.push(...walk(full, `${base}/${entry}`));
    } else {
      urls.push(`${base}/${entry}`);
    }
  }
  return urls;
}

const tiles = walk(basemapDir, "/basemap");
writeFileSync(outFile, JSON.stringify({ tiles }, null, 2));
console.log(`wrote ${outFile} with ${tiles.length} tile URLs`);

// Cache-busting (S7 fix round item 9): hash the tile list so CACHE_VERSION changes -- and sw.js's
// bytes change -- whenever the precached set changes, which is what makes browsers pick up the
// new worker. Also changes on every run via a run timestamp, so a plain re-deploy busts caches too.
const version = createHash("sha256").update(JSON.stringify(tiles)).update(String(Date.now())).digest("hex").slice(0, 12);
const swSource = readFileSync(swFile, "utf8");
const updated = swSource.replace(/const CACHE_VERSION = "[^"]*";/, `const CACHE_VERSION = "${version}";`);
writeFileSync(swFile, updated);
console.log(`stamped sw.js CACHE_VERSION = ${version}`);
