import Link from "next/link";
import { LumenMark } from "@/components/ui/LumenMark";
import { Badge } from "@/components/ui/Badge";
import type { RiskState } from "@/lib/colors";
import { CITY_STATE_COLOR } from "@/lib/colors";
import { formatTickClock } from "@/lib/format";

interface TopBarProps {
  scenarioLabel: string;
  islandingLabel: string;
  riskState: RiskState;
  riskLabel: string;
  tick: number;
  maxTick: number;
  live: boolean;
  agentAutonomy: string;
  scenarios?: { id: string; label: string }[];
  scenarioId?: string;
  onScenarioChange?: (id: string) => void;
  controllers?: { id: string; label: string }[];
  controllerId?: string;
  onControllerChange?: (id: string) => void;
  agentPaused?: boolean;
  onToggleAgentPaused?: () => void;
  onOpenAlerts?: () => void;
}

const RISK_TONE: Record<RiskState, "good" | "warn" | "serious" | "crit"> = {
  normal: "good",
  watch: "warn",
  warning: "serious",
  readiness: "warn",
  emergency: "crit",
  restoration: "good",
};

export function TopBar({
  scenarioLabel,
  islandingLabel,
  riskState,
  riskLabel,
  tick,
  maxTick,
  live,
  agentAutonomy,
  scenarios,
  scenarioId,
  onScenarioChange,
  controllers,
  controllerId,
  onControllerChange,
  agentPaused = false,
  onToggleAgentPaused,
  onOpenAlerts,
}: TopBarProps) {
  const pickerClass =
    "h-[24px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-1.5 text-[11px] text-console-ink";
  return (
    <header className="flex h-[52px] items-center gap-3 border-b border-console-line bg-console-panel px-3">
      <div className="flex items-center gap-2">
        <LumenMark size={26} ink="#e6eaf0" accent={CITY_STATE_COLOR[riskState]} />
        <div className="leading-tight">
          <div className="text-[13px] font-semibold">Lumen</div>
          <div className="text-[9.5px] text-console-ink-3">Operator console</div>
        </div>
      </div>
      <Badge label="Tallinn" tone="default" />
      {scenarios && onScenarioChange ? (
        <select
          aria-label="Scenario"
          className={pickerClass}
          value={scenarioId}
          onChange={(e) => onScenarioChange(e.target.value)}
        >
          {scenarios.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
      ) : (
        <Badge label={scenarioLabel} tone="default" />
      )}
      {controllers && onControllerChange ? (
        <select
          aria-label="Controller"
          className={pickerClass}
          value={controllerId}
          onChange={(e) => onControllerChange(e.target.value)}
        >
          {controllers.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>
      ) : (
        <Badge label={`Islanding: ${islandingLabel}`} tone="default" />
      )}
      <div className="flex-1" />
      <Badge label={riskLabel} tone={RISK_TONE[riskState]} />
      <span data-testid="tick-counter" className="font-mono-tabular text-[11.5px] text-console-ink-2">
        {formatTickClock(tick)} · tick {tick} / {maxTick}
      </span>
      <Badge label={live ? "LIVE" : "SNAPSHOT"} tone={live ? "good" : "default"} />
      {onToggleAgentPaused ? (
        <button
          type="button"
          onClick={onToggleAgentPaused}
          aria-pressed={agentPaused}
          className="inline-flex h-[24px] items-center gap-1.5 rounded-[var(--radius-sm)] px-2 font-mono-tabular text-[11px]"
          style={{ border: `1px solid ${agentPaused ? "var(--status-warn)" : "var(--map-feeder-flow)"}`, color: agentPaused ? "var(--status-warn)" : "var(--console-ink)" }}
        >
          Agent · {agentAutonomy} · {agentPaused ? "paused" : "online"}
        </button>
      ) : (
        <Badge label={`Agent · ${agentAutonomy} · online`} tone="accent" />
      )}
      {onOpenAlerts && (
        <button
          type="button"
          onClick={onOpenAlerts}
          className="h-[24px] rounded-[var(--radius-sm)] border border-console-line-2 px-2 text-[11px] text-console-ink-2 hover:text-console-ink"
        >
          Publish alert
        </button>
      )}
      <Link href="/replay" className="h-[24px] content-center rounded-[var(--radius-sm)] border border-console-line-2 px-2 text-[11px] text-console-ink-2 hover:text-console-ink">
        Replay
      </Link>
    </header>
  );
}
