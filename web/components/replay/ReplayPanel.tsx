import { Panel } from "@/components/ui/Panel";
import { CapacityRunwayChart, type CapacityRunwayPoint } from "@/components/charts/CapacityRunwayChart";
import { formatTickClock } from "@/lib/format";

interface ReplayPanelProps {
  title: string;
  controllerName: string;
  capacityPoints: CapacityRunwayPoint[];
  /** Current scrub position, hours into the horizon -- drives the capacity chart's "now" marker and
   * the map-state summary row below, kept in sync with the sibling panel by the shared scrubber in
   * the page. */
  nowHour: number;
  riskStateAtNow: number | undefined;
}

const RISK_LABEL: Record<number, string> = { 0: "Normal", 1: "Watch", 2: "Warning", 3: "Readiness", 4: "Emergency", 5: "Restoration" };

/**
 * One synced replay panel (current practice or Lumen) per docs/briefs/S8-lumen-web.md item 1: this
 * controller's own capacity runway and a compact map-state-equivalent summary line. Survival-runway
 * bars are shared, not duplicated per panel -- `SurvivalRunwayChart` already draws Lumen vs baseline
 * as two bars per tier in one chart (docs/design/README.md), so the page renders that once, above
 * both panels. The full map/city geometry isn't available to a replay (its compact series has no
 * per-cell detail, only city totals -- see replayView.ts's `seriesToCapacityPoints` doc), so this
 * shows the risk-state label at the scrub position instead of redrawing the map -- a documented gap,
 * not a missing map bug.
 */
export function ReplayPanel({ title, controllerName, capacityPoints, nowHour, riskStateAtNow }: ReplayPanelProps) {
  return (
    <Panel title={title} bodyClassName="flex flex-col gap-3 p-3">
      <div className="flex items-center justify-between text-[11px] text-console-ink-3">
        <span className="font-mono-tabular text-console-ink-2">{controllerName}</span>
        <span>
          {formatTickClock(Math.round(nowHour * 4))} · {riskStateAtNow != null ? (RISK_LABEL[riskStateAtNow] ?? riskStateAtNow) : "—"}
        </span>
      </div>
      <div>
        <p className="mb-1 text-[10px] uppercase tracking-wide text-console-ink-3">Capacity runway (city totals)</p>
        <CapacityRunwayChart points={capacityPoints} nowHour={nowHour} showShortfall />
      </div>
    </Panel>
  );
}
