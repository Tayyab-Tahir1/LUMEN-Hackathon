// Rasterizes the maskable Lumen mark SVG into the PNG sizes manifest.webmanifest references
// (192/512 maskable, 180 apple-touch-icon). Run once; commit the PNGs (binary, not regenerated
// on every build). Uses `sharp`, already a web/ dependency (no new install).
import sharp from "sharp";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const __dirname = dirname(fileURLToPath(import.meta.url));
const srcSvg = join(__dirname, "..", "public", "icons", "lumen-mark-maskable.svg");
const outDir = join(__dirname, "..", "public", "icons");

const sizes = [192, 512];

for (const size of sizes) {
  const out = join(outDir, `icon-${size}.png`);
  await sharp(srcSvg, { density: 384 }).resize(size, size).png().toFile(out);
  console.log(`wrote ${out}`);
}

const appleOut = join(outDir, "apple-touch-icon.png");
await sharp(srcSvg, { density: 384 }).resize(180, 180).png().toFile(appleOut);
console.log(`wrote ${appleOut}`);
