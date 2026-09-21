import type { MapMode } from "@/lib/map/mapLayers";
import { GLYPHS, type GlyphKind } from "@/lib/map/siteGlyphs";
import { TIER_COLOR } from "@/lib/colors";

interface Swatch {
  label: string;
  kind: "fill" | "line" | "dot";
  color: string;
  /** Fill swatch opacity — defaults to 0.7. Distinguishes the island's two fill states (S5 final
   * round item 1: a member cell still being shed stays island green, just dimmer, never plain dark). */
  opacity?: number;
}

const EMERGENCY_SWATCHES: Swatch[] = [
  { label: "Island · essential served", kind: "fill", color: "#1d7d6b" },
  { label: "Island · essential shed", kind: "fill", color: "#1d7d6b", opacity: 0.33 },
  { label: "T3 rotation · group on", kind: "fill", color: "#8a8a2a" },
  { label: "Dark · unserved", kind: "fill", color: "#0d1117" },
  { label: "Feeder flow (kW)", kind: "line", color: "#8ad6ea" },
  { label: "District", kind: "line", color: "#3a4657" },
];

const NORMAL_SWATCHES: Swatch[] = [
  { label: "V2G available per cell", kind: "fill", color: "#8ad6ea" },
  { label: "District", kind: "line", color: "#3a4657" },
];

interface GlyphSwatch {
  label: string;
  kind: GlyphKind;
  shape: "circle" | "square";
  bg: string;
  ink: string;
}

/** Three site rows, matching the expanded map's legend exactly — see MapExpanded.dc.html. */
const SITE_ROWS: GlyphSwatch[][] = [
  [
    { label: "Hospital", kind: "hospital", shape: "circle", bg: TIER_COLOR.T0, ink: "#ffffff" },
    { label: "Telecom", kind: "telecom", shape: "circle", bg: TIER_COLOR.T0, ink: "#ffffff" },
    { label: "Water", kind: "water_works", shape: "circle", bg: TIER_COLOR.T0, ink: "#ffffff" },
    { label: "Fire", kind: "fire_station", shape: "circle", bg: TIER_COLOR.T0D, ink: "#ffffff" },
    { label: "Police", kind: "police", shape: "circle", bg: TIER_COLOR.T0D, ink: "#ffffff" },
    { label: "Ambulance", kind: "ambulance_station", shape: "circle", bg: TIER_COLOR.T0D, ink: "#ffffff" },
  ],
  [
    { label: "Airport", kind: "airport", shape: "square", bg: TIER_COLOR.T0D, ink: "#ffffff" },
    { label: "Port", kind: "port", shape: "square", bg: TIER_COLOR.T0D, ink: "#ffffff" },
    { label: "Rail", kind: "rail_station", shape: "square", bg: TIER_COLOR.T1, ink: "#ffffff" },
    { label: "Bus depot", kind: "bus", shape: "square", bg: "#4db5d6", ink: "#0f1216" },
    { label: "Tram depot", kind: "tram_depot", shape: "square", bg: TIER_COLOR.T4, ink: "#ffffff" },
  ],
];

/** SVG paths from `GLYPHS` are a static, self-authored constant (no external/user input) — see
 * siteGlyphs.ts — so rendering them via `dangerouslySetInnerHTML` here is the same trust boundary as
 * shipping an icon-font SVG sprite, not a sanitisation risk. */
function LegendGlyph({ kind, shape, bg, ink }: GlyphSwatch) {
  const bgShape =
    shape === "circle" ? (
      <circle cx="7" cy="7" r="6" fill={bg} stroke="#0f1216" strokeWidth="1.2" />
    ) : (
      <rect x="1" y="1" width="12" height="12" rx="2" fill={bg} stroke="#0f1216" strokeWidth="1.2" />
    );
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" className="shrink-0">
      {bgShape}
      <g
        transform="translate(2.56 2.56) scale(0.37)"
        fill="none"
        stroke={ink}
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        dangerouslySetInnerHTML={{ __html: GLYPHS[kind] }}
      />
    </svg>
  );
}

interface MapLegendProps {
  mode: MapMode;
  expanded: boolean;
  showWelfare?: boolean;
  /** Current map zoom — transport-hub legend rows appear once their markers do (zoom ≥ 13, per
   * `SMALL_TIER_MIN_ZOOM` in mapLayers.ts), not only in the expanded full-screen map. */
  zoom?: number;
}

const TRANSPORT_MIN_ZOOM = 13;

export function MapLegend({ mode, expanded, showWelfare, zoom = 0 }: MapLegendProps) {
  const swatches = mode === "emergency" ? EMERGENCY_SWATCHES : NORMAL_SWATCHES;
  const showTransportRow = mode === "emergency" && (expanded || zoom >= TRANSPORT_MIN_ZOOM);
  return (
    <div className="absolute bottom-3 left-3 z-10 max-w-[300px] rounded-[var(--radius-md)] border border-console-line bg-console-panel/95 p-2.5 text-[10.5px] text-console-ink-2">
      <ul className="flex flex-col gap-1.5">
        {swatches.map((s) => (
          <li key={s.label} className="flex items-center gap-2">
            {s.kind === "line" ? (
              <span className="h-0.5 w-3.5" style={{ background: s.color }} />
            ) : (
              <span
                className="h-2.5 w-2.5 rounded-[2px] border border-console-line-2"
                style={{ background: s.color, opacity: s.opacity ?? 0.7 }}
              />
            )}
            <span>{s.label}</span>
          </li>
        ))}
        {mode === "emergency" && expanded ? (
          SITE_ROWS.map((row, i) => (
            <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-console-line pt-1.5">
              {row.map((g) => (
                <span key={g.label} className="flex items-center gap-1.5">
                  <LegendGlyph {...g} />
                  {g.label}
                </span>
              ))}
            </li>
          ))
        ) : (
          <>
            <li className="flex items-center gap-2">
              <LegendGlyph label="Hospital" kind="hospital" shape="circle" bg={TIER_COLOR.T0} ink="#ffffff" />
              <span>Hospital</span>
              <LegendGlyph label="Fire / Police" kind="police" shape="circle" bg={TIER_COLOR.T0D} ink="#ffffff" />
              <span>Fire / Police / Ambulance</span>
            </li>
            {showTransportRow && (
              <li className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-console-line pt-1.5">
                {SITE_ROWS[1].map((g) => (
                  <span key={g.label} className="flex items-center gap-1.5">
                    <LegendGlyph {...g} />
                    {g.label}
                  </span>
                ))}
              </li>
            )}
          </>
        )}
        <li className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full" style={{ background: TIER_COLOR.T1 }} />
          <span>T1 shelter (school, hall)</span>
        </li>
        {showWelfare && (
          <li className="flex flex-col gap-1.5 border-t border-console-line pt-1.5">
            <span className="text-[10px] uppercase tracking-wide text-console-ink-3">Welfare</span>
            <span className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full border-[1.5px]" style={{ borderColor: "#e0474a", background: "transparent" }} />
              <span>Need help (ring)</span>
            </span>
            <span className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: "#c98a06" }} />
              <span>Outage reported</span>
            </span>
            <span className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: "#2fa84f" }} />
              <span>OK / volunteer EV</span>
            </span>
          </li>
        )}
      </ul>
    </div>
  );
}
