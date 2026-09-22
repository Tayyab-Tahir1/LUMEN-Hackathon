import Link from "next/link";
import { LumenMark } from "@/components/ui/LumenMark";
import { Badge } from "@/components/ui/Badge";
import { DataPopoverButton } from "./DataPopoverButton";
import type { RiskState } from "@/lib/colors";
import { CITY_STATE_COLOR } from "@/lib/colors";
import { formatTickClock } from "@/lib/format";
import type { DataButtonStatus } from "@/lib/console/dataStatus";

interface TopBarProps {
  scenarioLabel: string;
  islandingLabel: string;
  riskState: RiskState;
  riskLabel: string;
  tick: number;
  maxTick: number;
  live: boolean;
  agentAutonomy: string;
  /** `applicable`/`reason` (S8 pilot round 3: "cold snap is not true for Valencia") -- every
   * scenario for the selected city is still listed (never filtered out), but a non-applicable one
   * is greyed out via `disabled` with `reason` as its tooltip, so an operator can see the full
   * case library and why a preset doesn't apply here rather than wondering where it went. */
  scenarios?: { id: string; label: string; applicable: boolean; reason: string | null }[];
  scenarioId?: string;
  onScenarioChange?: (id: string) => void;
  controllers?: { id: string; label: string }[];
  controllerId?: string;
  onControllerChange?: (id: string) => void;
  /** City picker (S8 pilot-fix follow-up: `GET /cities` now lists more than Tallinn) -- omit both
   * to keep the old static "Tallinn" badge, same optional-controlled-vs-static-badge pattern as
   * `scenarios`/`onScenarioChange` above. */
  cities?: { id: string; label: string }[];
  cityId?: string;
  onCityChange?: (id: string) => void;
  /**
   * Everything that used to be individual chips in the main row (Elering/Weather feed age,
   * Refresh, baseline toggle, overlay summary) now lives behind one "Data" popover button, whose
   * own label carries the worst status -- the individual chips were, together with the city/
   * scenario/controller pickers, wide enough to wrap the bar onto multiple lines at 1440px
   * (supervisor follow-up). `dataStatus` omitted keeps the button hidden entirely.
   */
  dataStatus?: DataButtonStatus;
  showEleringChip?: boolean;
  eleringName?: string;
  overlaySummaryLabel?: string | null;
  baseline?: boolean;
  onToggleBaseline?: () => void;
  agentPaused?: boolean;
  onToggleAgentPaused?: () => void;
  onOpenAlerts?: () => void;
  /** S9 "attach to an existing run" mode (docs/LIVE.md beat 5, `?run=<id>`): the city/scenario/
   * controller pickers still show the attached run's real values but can't be changed from here --
   * only the console page's own `?run=` URL param controls which run is open. */
  pickersDisabled?: boolean;
  /** Set while attached to an externally-created run instead of one this console created itself. */
  attachedLabel?: string | null;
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
  cities,
  cityId,
  onCityChange,
  dataStatus,
  showEleringChip = true,
  eleringName = "Elering",
  overlaySummaryLabel,
  baseline = false,
  onToggleBaseline,
  agentPaused = false,
  onToggleAgentPaused,
  onOpenAlerts,
  pickersDisabled = false,
  attachedLabel,
}: TopBarProps) {
  const pickerClass =
    "h-[24px] min-w-0 rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-1.5 text-[11px] text-console-ink";
  return (
    <header className="flex h-[52px] min-w-0 flex-nowrap items-center gap-2 border-b border-console-line bg-console-panel px-3">
      <div className="flex shrink-0 items-center gap-2">
        <LumenMark size={26} ink="#e6eaf0" accent={CITY_STATE_COLOR[riskState]} />
        <div className="hidden leading-tight sm:block">
          <div className="text-[13px] font-semibold">Lumen</div>
          <div className="text-[9.5px] text-console-ink-3">Operator console</div>
        </div>
      </div>
      {cities && onCityChange ? (
        <select aria-label="City" disabled={pickersDisabled} className={`${pickerClass} max-w-[100px] shrink`} value={cityId} onChange={(e) => onCityChange(e.target.value)}>
          {cities.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>
      ) : (
        <Badge label="Tallinn" tone="default" />
      )}
      {scenarios && onScenarioChange ? (
        <select
          aria-label="Scenario"
          disabled={pickersDisabled}
          className={`${pickerClass} max-w-[150px] shrink`}
          value={scenarioId}
          onChange={(e) => onScenarioChange(e.target.value)}
        >
          {scenarios.map((s) => (
            <option key={s.id} value={s.id} disabled={!s.applicable} title={s.reason ?? undefined}>
              {s.applicable ? s.label : `${s.label} — not applicable`}
            </option>
          ))}
        </select>
      ) : (
        <Badge label={scenarioLabel} tone="default" />
      )}
      {controllers && onControllerChange ? (
        <select
          aria-label="Controller"
          disabled={pickersDisabled}
          className={`${pickerClass} max-w-[130px] shrink`}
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
      <div className="min-w-2 flex-1" />
      {attachedLabel && <Badge label={attachedLabel} tone="accent" />}
      <Badge label={riskLabel} tone={RISK_TONE[riskState]} />
      <span
        data-testid="tick-counter"
        data-live={live}
        className={`shrink-0 font-mono-tabular text-[11.5px] ${live ? "text-status-good" : "text-console-ink-2"}`}
        title={live ? "Streaming live" : "Snapshot -- playback paused"}
      >
        {live ? "● " : ""}
        {formatTickClock(tick)} · tick {tick} / {maxTick}
      </span>
      {dataStatus && (
        <DataPopoverButton
          status={dataStatus}
          showElering={showEleringChip}
          eleringName={eleringName}
          overlaySummaryLabel={overlaySummaryLabel}
          baseline={baseline}
          onToggleBaseline={onToggleBaseline}
        />
      )}
      {onToggleAgentPaused ? (
        <button
          type="button"
          onClick={onToggleAgentPaused}
          aria-pressed={agentPaused}
          className="inline-flex h-[24px] shrink-0 items-center gap-1.5 rounded-[var(--radius-sm)] px-2 font-mono-tabular text-[11px]"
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
          className="h-[24px] shrink-0 rounded-[var(--radius-sm)] border border-console-line-2 px-2 text-[11px] text-console-ink-2 hover:text-console-ink"
        >
          Publish alert
        </button>
      )}
      <Link href="/replay" className="h-[24px] shrink-0 content-center rounded-[var(--radius-sm)] border border-console-line-2 px-2 text-[11px] text-console-ink-2 hover:text-console-ink">
        Replay
      </Link>
    </header>
  );
}
