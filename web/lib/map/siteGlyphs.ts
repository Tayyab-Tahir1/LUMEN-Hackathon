/**
 * Site marker pictograms — ported from `GLYPHS` in docs/design/canvas/build_realmap.py (the single
 * source of truth per docs/design/README.md's "Map" section): 24-grid stroke paths, width 2.4, round
 * caps, drawn white/dark on a tier-coloured background. Rendered here as small SVG data URIs and fed
 * to deck.gl's `IconLayer` via `getIcon`, which auto-packs them into a shared atlas at runtime — the
 * same visual result as a build-time atlas, without a separate build script or `public/icons/` tree.
 */

export type GlyphKind =
  | "hospital"
  | "ambulance_station"
  | "telecom"
  | "wastewater_plant"
  | "water_works"
  | "fire_station"
  | "police"
  | "defence"
  | "airport"
  | "port"
  | "rail_station"
  | "tram_depot"
  | "bus"
  | "shelter"
  | "pharmacy"
  | "fuel"
  | "supermarket"
  | "industrial"
  | "charger"
  | "battery"
  | "genset"
  | "pv"
  | "grid";

export const GLYPHS: Record<GlyphKind, string> = {
  hospital: '<path d="M12 6v12M6 12h12"/>',
  ambulance_station: '<path d="M12 6v12M6 12h12"/>',
  telecom: '<path d="M12 21v-9"/><path d="M8.5 8.5a5 5 0 0 1 7 0"/><path d="M6 6a8.5 8.5 0 0 1 12 0"/>',
  wastewater_plant: '<path d="M12 4c-3 4-6 7-6 10a6 6 0 0 0 12 0c0-3-3-6-6-10Z"/>',
  water_works: '<path d="M12 4c-3 4-6 7-6 10a6 6 0 0 0 12 0c0-3-3-6-6-10Z"/>',
  fire_station: '<path d="M12 4c1 3 4 5 4 9a4 4 0 0 1-8 0c0-2 1-3 1.5-4 .5 1.5 1.5 2 1.5 2C11 8 11 6 12 4Z"/>',
  police: '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3Z"/>',
  defence: '<path d="M12 3l2.6 5.6 6.1.7-4.5 4.2 1.2 6L12 16.5 6.6 19.5l1.2-6L3.3 9.3l6.1-.7L12 3Z"/>',
  airport: '<path d="M12 3v6M12 9l-9 4v2l9-2.5M12 9l9 4v2l-9-2.5M12 12.5V19M12 19l-3 1.5V22l3-1 3 1v-1.5L12 19"/>',
  port: '<path d="M4 18c2 1.5 4 1.5 6 0s4-1.5 6 0 4 1.5 4 0M6 15l-1-4h14l-1 4M8 11V8h8v3M12 8V5"/>',
  rail_station: '<rect x="6" y="3" width="12" height="13" rx="2"/><path d="M6 10h12M9 16l-2 4M15 16l2 4M9.5 13h.01M14.5 13h.01"/>',
  tram_depot: '<rect x="6" y="6" width="12" height="11" rx="2"/><path d="M6 12h12M12 6V3M9 3h6M9 17l-1.5 3M15 17l1.5 3"/>',
  bus: '<rect x="5" y="4" width="14" height="14" rx="2"/><path d="M5 11h14M8 21v-3M16 21v-3M8.5 15h.01M15.5 15h.01"/>',
  shelter: '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/>',
  pharmacy: '<rect x="4" y="9" width="16" height="6" rx="3" transform="rotate(-45 12 12)"/><path d="M9 9l6 6"/>',
  fuel: '<path d="M5 21V5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v16M5 21h10M8 8h4M15 9h2a2 2 0 0 1 2 2v6a1.5 1.5 0 0 0 3 0V9l-3-3"/>',
  supermarket: '<path d="M3 4h2l2.5 11h10l2-7H7M9 20h.01M16 20h.01"/>',
  industrial: '<path d="M3 21V10l5 3V10l5 3V10l5 3V5h3v16H3Z"/>',
  charger: '<path d="M9 3v4M15 3v4M6 7h12v4a6 6 0 0 1-12 0V7ZM12 17v4"/>',
  battery: '<rect x="3" y="7" width="16" height="10" rx="2"/><path d="M21 10v4M7 10v4M11 10v4"/>',
  genset: '<rect x="3" y="8" width="18" height="10" rx="2"/><path d="M12 10l-2 3h4l-2 3"/>',
  pv: '<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
  grid: '<path d="M13 3 6 14h5l-1 7 7-11h-5l1-7Z"/>',
};

export type MarkerShape = "circle" | "square" | "defence";

export interface MarkerIconSpec {
  kind: GlyphKind;
  shape: MarkerShape;
  /** Background fill (circle/square) or stroke (defence outline). */
  bg: string;
  /** Glyph stroke colour. */
  ink: string;
  /** Marker outline colour (circle/square background stroke). Ignored for "defence". */
  outline?: string;
}

export const ATLAS_PX = 48;
const CENTER = ATLAS_PX / 2;
const BG_RADIUS = 20; // leaves a couple of px of padding inside the 48px canvas
const GLYPH_SCALE = (2 * BG_RADIUS * 0.74) / 24;
const GLYPH_OFFSET = CENTER - 12 * GLYPH_SCALE;

function glyphGroup(kind: GlyphKind, ink: string): string {
  return (
    `<g transform="translate(${GLYPH_OFFSET.toFixed(2)} ${GLYPH_OFFSET.toFixed(2)}) scale(${GLYPH_SCALE.toFixed(3)})" ` +
    `fill="none" stroke="${ink}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">${GLYPHS[kind]}</g>`
  );
}

function markerSvg(spec: MarkerIconSpec): string {
  const outline = spec.outline ?? "#0f1216";
  let bg: string;
  if (spec.shape === "circle") {
    bg = `<circle cx="${CENTER}" cy="${CENTER}" r="${BG_RADIUS}" fill="${spec.bg}" stroke="${outline}" stroke-width="1.5"/>`;
  } else if (spec.shape === "square") {
    bg = `<rect x="${CENTER - BG_RADIUS}" y="${CENTER - BG_RADIUS}" width="${2 * BG_RADIUS}" height="${2 * BG_RADIUS}" rx="4" fill="${spec.bg}" stroke="${outline}" stroke-width="1.5"/>`;
  } else {
    // Defence (opaque): a 45°-rotated square outline, dark fill, tier-coloured stroke — no separate
    // background shape behind the glyph, per build_realmap.py's `site_marker` T0D-opaque branch.
    const half = BG_RADIUS * 0.82;
    bg = `<rect x="${CENTER - half}" y="${CENTER - half}" width="${2 * half}" height="${2 * half}" rx="3" fill="#0f1216" fill-opacity=".7" stroke="${spec.bg}" stroke-width="2" transform="rotate(45 ${CENTER} ${CENTER})"/>`;
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${ATLAS_PX}" height="${ATLAS_PX}" viewBox="0 0 ${ATLAS_PX} ${ATLAS_PX}">${bg}${glyphGroup(spec.kind, spec.ink)}</svg>`;
}

function toDataUri(svg: string): string {
  if (typeof window === "undefined" || typeof window.btoa !== "function") {
    return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
  }
  return `data:image/svg+xml;base64,${window.btoa(unescape(encodeURIComponent(svg)))}`;
}

const iconCache = new Map<string, string>();

export function specId(spec: MarkerIconSpec): string {
  return `${spec.kind}|${spec.shape}|${spec.bg}|${spec.ink}|${spec.outline ?? ""}`;
}

/** Marker icon as a `data:image/svg+xml` URI, cached by spec so repeated map points share one image. */
export function markerIconUrl(spec: MarkerIconSpec): string {
  const id = specId(spec);
  const cached = iconCache.get(id);
  if (cached) return cached;
  const uri = toDataUri(markerSvg(spec));
  iconCache.set(id, uri);
  return uri;
}

/** A small filled triangle, used as the feeder-flow arrowhead icon (one shared spec, no marker table
 * entry) — solid white so deck.gl's `IconLayer.getColor` can tint it per-datum like a mask icon. */
const ARROW_SVG = `<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"><path d="M3 5 L21 12 L3 19 Z" fill="#ffffff"/></svg>`;
let arrowIconUri: string | null = null;
export function arrowIconUrl(): string {
  if (!arrowIconUri) arrowIconUri = toDataUri(ARROW_SVG);
  return arrowIconUri;
}

/**
 * Stroke-only marker: the raw 24-grid glyph path with no background shape, for the T1 shelter house
 * at expanded zoom (docs/design/README.md: "stroke-only house 9 px expanded" vs the plain dot used at
 * console zoom). Own atlas size (24px, matching the glyph's native grid) since there's no background
 * circle to pad around.
 */
const STROKE_ONLY_PX = 24;
export function strokeOnlyIconUrl(kind: GlyphKind, ink: string): string {
  const id = `stroke-only|${kind}|${ink}`;
  const cached = iconCache.get(id);
  if (cached) return cached;
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="${STROKE_ONLY_PX}" height="${STROKE_ONLY_PX}" viewBox="0 0 24 24">` +
    `<g fill="none" stroke="${ink}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${GLYPHS[kind]}</g></svg>`;
  const uri = toDataUri(svg);
  iconCache.set(id, uri);
  return uri;
}
