import { Sparkline } from "@/components/charts/Sparkline";
import { formatMw } from "@/lib/format";
import { SOURCE_COLOR } from "@/lib/colors";

export interface SourceRow {
  label: string;
  color: string;
  nowKw: number;
  gwh72h: number;
  history: number[];
  /** True when this source has no matching DerAssetRecord `kind` — renders "—" instead of a fake zero. */
  notExposed?: boolean;
}

export function defaultSourceRows(): { label: string; color: string }[] {
  return [
    { label: "Private EVs", color: SOURCE_COLOR.privateEv },
    { label: "Buses", color: SOURCE_COLOR.buses },
    { label: "Taxi / car-share", color: SOURCE_COLOR.taxi },
    { label: "Batteries", color: SOURCE_COLOR.batteries },
    { label: "Gensets", color: SOURCE_COLOR.gensets },
    { label: "PV", color: SOURCE_COLOR.pv },
  ];
}

/** One row per DER source with its own baseline sparkline plus "MW now" and "72 h GWh" — per design README. */
export function SourceRows({ rows }: { rows: SourceRow[] }) {
  return (
    <ul className="flex flex-col gap-1.5 px-3 py-2 text-[11px]">
      {rows.map((r) => (
        <li
          key={r.label}
          className="flex items-center gap-2"
          title={r.notExposed ? "not exposed by API yet — see S5 fix-round report" : undefined}
        >
          <span className="h-2 w-2 shrink-0 rounded-[2px]" style={{ background: r.color }} />
          <span className="w-[104px] shrink-0 truncate text-console-ink-2">{r.label}</span>
          {r.notExposed ? (
            <span className="text-console-ink-3">no per-fleet-type data</span>
          ) : (
            <>
              <Sparkline values={r.history} color={r.color} />
              <span className="ml-auto shrink-0 font-mono-tabular text-console-ink">{formatMw(r.nowKw)}</span>
              <span className="w-[64px] shrink-0 text-right font-mono-tabular text-console-ink-3">
                {r.gwh72h.toFixed(2)} GWh
              </span>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}
