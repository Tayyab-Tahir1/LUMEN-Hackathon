import type { MetadataRoute } from "next";

/** Served at `/manifest.webmanifest` (Next's `app/manifest.ts` file convention). Icons are
 * pre-rasterized PNGs (`scripts/gen-pwa-icons.mjs`) from the "Cell" mark spec in
 * docs/design/README.md: white mark on teal #0f6e8c, maskable safe zone. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Lumen — resident app",
    short_name: "Lumen",
    description: "See what your city looks like in a blackout, and help keep it running.",
    start_url: "/citizen/start",
    scope: "/",
    display: "standalone",
    background_color: "#faf7f2",
    theme_color: "#0f6e8c",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "maskable" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
