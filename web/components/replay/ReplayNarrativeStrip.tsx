import type { ReplayNarrative } from "@/lib/api/fixtures/s8/replays";
import { narrativeSourceLine } from "@/lib/replay/replayView";

/** Narrative strip with the anchor facts and their source, per docs/briefs/S8-lumen-web.md item 1
 * ("a narrative strip with the anchor facts and sources from the API"). */
export function ReplayNarrativeStrip({ narrative }: { narrative: ReplayNarrative }) {
  return (
    <div className="flex flex-col gap-1 rounded-[var(--radius-md)] border border-console-line bg-console-panel-2 p-3 text-[11.5px]">
      <p className="text-console-ink">{narrative.narrative}</p>
      <p className="text-console-ink-3">
        Source: <span className="text-console-ink-2">{narrativeSourceLine(narrative)}</span>
      </p>
    </div>
  );
}
