"use client";

import { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { ComparePanel } from "@/components/replay/ComparePanel";
import { CompareDeltaTable } from "@/components/replay/CompareDeltaTable";
import { useScenariosQuery, useCreateCompareMutation, useCompareStatusQuery } from "@/lib/api/queries";
import { summariesForCompare, compareDeltaRows } from "@/lib/console/compareView";

const BASELINE_CONTROLLERS = [
  { id: "tallinn_line_rotation", label: "Tallinn — line rotation" },
  { id: "valencia_gensets_only", label: "Valencia — gensets only" },
  { id: "lviv_groups_diesel", label: "Lviv — groups + diesel" },
];

/** Replay compare shell (docs/briefs/S6-lumen-web.md item 7): current practice vs Lumen, via
 * `POST /compare` — data only, per the brief ("charts can be simple"). A dedicated route rather than a
 * console overlay since a compare run takes all four controllers through the full scenario horizon
 * and has nothing to do with the console's own live run/playback state. */
export default function ReplayPage() {
  const { data: scenarios } = useScenariosQuery();
  const [scenarioId, setScenarioId] = useState("tallinn_coldsnap");
  const [baseline, setBaseline] = useState(BASELINE_CONTROLLERS[0].id);
  const [compareId, setCompareId] = useState<string | null>(null);

  const createCompare = useCreateCompareMutation();
  const { data: status } = useCompareStatusQuery(compareId);
  const { baseline: baselineSummary, lumen: lumenSummary } = summariesForCompare(status?.results, baseline);

  return (
    <div className="flex min-h-screen flex-col gap-4 bg-console-bg p-6 text-console-ink">
      <div className="flex items-center gap-3">
        <Link href="/console" className="text-console-ink-3 hover:text-console-ink">
          ← Console
        </Link>
        <h1 className="text-[15px] font-semibold">Replay — current practice vs Lumen</h1>
      </div>

      <div className="flex items-center gap-3 text-[11.5px]">
        <select
          value={scenarioId}
          onChange={(e) => setScenarioId(e.target.value)}
          className="h-[28px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-2"
        >
          {(scenarios ?? [{ id: scenarioId, event_name: scenarioId }]).map((s) => (
            <option key={s.id} value={s.id}>
              {s.event_name}
            </option>
          ))}
        </select>
        <select
          value={baseline}
          onChange={(e) => setBaseline(e.target.value)}
          className="h-[28px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-2"
        >
          {BASELINE_CONTROLLERS.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>
        <Button
          disabled={createCompare.isPending || status?.status === "running" || status?.status === "pending"}
          onClick={() => createCompare.mutate({ scenario_id: scenarioId }, { onSuccess: (d) => setCompareId(d.compare_id) })}
        >
          Run comparison
        </Button>
        {status && <span className="text-console-ink-3">status: {status.status}</span>}
      </div>

      <CompareDeltaTable rows={compareDeltaRows(baselineSummary, lumenSummary)} />

      <div className="grid grid-cols-2 gap-4">
        <ComparePanel title={`Current practice — ${baseline}`} summary={baselineSummary} />
        <ComparePanel title="Lumen (coordinated MILP)" summary={lumenSummary} />
      </div>
    </div>
  );
}
