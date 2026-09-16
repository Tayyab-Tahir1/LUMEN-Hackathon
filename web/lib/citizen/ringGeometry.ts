/** Pure SVG-arc geometry for the resident app's energy-share ring (docs/design/README.md:
 * "battery-share ring (reserve · available to city · charge target) drawn from the numbers").
 * Framework-free so it's unit-testable without rendering. */

export interface RingSegment {
  key: string;
  fraction: number; // 0-1, share of the ring's circumference
  color: string;
}

export interface RingArc {
  key: string;
  color: string;
  path: string;
}

const GAP_DEG = 2.4; // thin surface gap between segments, per dataviz mark spec (2px-equivalent)

function polarToCartesian(cx: number, cy: number, r: number, angleDeg: number): [number, number] {
  const rad = ((angleDeg - 90) * Math.PI) / 180;
  return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
}

function arcPath(cx: number, cy: number, r: number, startDeg: number, endDeg: number): string {
  const [sx, sy] = polarToCartesian(cx, cy, r, startDeg);
  const [ex, ey] = polarToCartesian(cx, cy, r, endDeg);
  const largeArc = endDeg - startDeg > 180 ? 1 : 0;
  return `M ${sx} ${sy} A ${r} ${r} 0 ${largeArc} 1 ${ex} ${ey}`;
}

/** Lays segments clockwise from 12 o'clock. Fractions that don't sum to 1 leave the remainder
 * uncovered (rendered as the ring's own background stroke) rather than being silently rescaled --
 * a ring that doesn't add up to 100% should look incomplete, not lie about it. Segments with a
 * fraction too small to clear the gap are skipped entirely rather than drawn as a negative-length arc. */
export function ringArcs(cx: number, cy: number, r: number, segments: RingSegment[]): RingArc[] {
  const circumferenceDeg = 360;
  let cursor = 0;
  const arcs: RingArc[] = [];
  for (const segment of segments) {
    const sweep = Math.max(0, segment.fraction) * circumferenceDeg;
    if (sweep <= GAP_DEG) {
      cursor += sweep;
      continue;
    }
    const start = cursor + GAP_DEG / 2;
    const end = cursor + sweep - GAP_DEG / 2;
    arcs.push({ key: segment.key, color: segment.color, path: arcPath(cx, cy, r, start, end) });
    cursor += sweep;
  }
  return arcs;
}
