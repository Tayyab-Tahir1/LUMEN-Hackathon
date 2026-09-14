import type { HoverCardContent } from "@/lib/map/hoverContent";

interface MapHoverCardProps {
  x: number;
  y: number;
  content: HoverCardContent;
}

/**
 * Hover summary card — name, tier, 3-6 numbers, "click for details" — per docs/design/README.md's
 * interaction model. Shown after a 150ms delay by the caller (`MapPanel`); this component itself is
 * just the positioned card, so it mounts/unmounts instantly once the caller decides to show it.
 */
export function MapHoverCard({ x, y, content }: MapHoverCardProps) {
  return (
    <div
      className="pointer-events-none absolute z-10 w-[220px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel/95 p-2 text-[10.5px] shadow-lg"
      style={{ left: x + 12, top: y - 8 }}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="truncate font-medium text-console-ink">{content.title}</span>
        {content.tier && <span className="shrink-0 text-console-ink-3">{content.tier}</span>}
      </div>
      <ul className="mt-1 flex flex-col gap-0.5 text-console-ink-2">
        {content.rows.map((row, i) => (
          <li key={i}>{row}</li>
        ))}
      </ul>
      <div className="mt-1 text-[9.5px] text-console-ink-3">click for details</div>
    </div>
  );
}
