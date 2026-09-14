import type { IslandPathResult } from "@/lib/console/islandPath";
import { formatKw } from "@/lib/format";

/** Power flow drawer tab: the anchor-outward path that reaches this cell, plus its island's overall
 * served-vs-essential headroom (docs/briefs/S6-lumen-web.md item 2: "island path, headroom"). */
export function DrawerPowerFlow({ result }: { result: IslandPathResult | null }) {
  if (!result) {
    return <p className="text-console-ink-3">Grid-connected — not a member of any island this tick.</p>;
  }
  return (
    <div className="flex flex-col gap-3">
      <div>
        <div className="mb-1 text-[10px] uppercase tracking-wide text-console-ink-3">Path from anchor · {result.islandId}</div>
        <div className="flex flex-wrap items-center gap-1 font-mono-tabular text-console-ink">
          {result.path.map((cellId, i) => (
            <span key={cellId} className="flex items-center gap-1">
              {i > 0 && <span className="text-console-ink-3">→</span>}
              <span className={i === result.path.length - 1 ? "rounded-[var(--radius-sm)] border border-console-line-2 px-1" : ""}>{cellId}</span>
            </span>
          ))}
        </div>
      </div>
      <dl className="flex flex-col gap-1.5">
        <div className="flex items-baseline justify-between">
          <dt className="text-console-ink-3">Island served / essential</dt>
          <dd className="font-mono-tabular text-console-ink">
            {formatKw(result.servedKw)} / {formatKw(result.essentialKw)}
          </dd>
        </div>
        <div className="flex items-baseline justify-between">
          <dt className="text-console-ink-3">Headroom</dt>
          <dd className={`font-mono-tabular ${result.headroomKw < 0 ? "text-status-serious" : "text-status-good"}`}>
            {result.headroomKw >= 0 ? "+" : ""}
            {formatKw(result.headroomKw)}
          </dd>
        </div>
      </dl>
    </div>
  );
}
