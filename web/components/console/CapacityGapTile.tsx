import { Panel } from "@/components/ui/Panel";
import { formatKw } from "@/lib/format";

export interface Lever {
  label: string;
  addedKw: number;
}

interface CapacityGapTileProps {
  gapKw: number;
  demandKw: number;
  derKw: number;
  worstHourLabel: string;
  levers: Lever[];
}

export function CapacityGapTile({ gapKw, demandKw, derKw, worstHourLabel, levers }: CapacityGapTileProps) {
  return (
    <div className="grid grid-cols-2 gap-2">
      <Panel title={`Capacity gap · ${worstHourLabel}`} bodyClassName="p-3">
        <div className="font-mono-tabular text-2xl font-semibold text-status-warn">{formatKw(gapKw)}</div>
        <div className="mt-1 text-[10.5px] text-console-ink-3">
          essential {formatKw(demandKw)} vs DER {formatKw(derKw)}
        </div>
      </Panel>
      <Panel title="Levers to close" bodyClassName="flex flex-col gap-1.5 p-3">
        {levers.map((l) => (
          <div key={l.label} className="flex items-center justify-between text-[11px]">
            <span className="truncate text-console-ink-2">{l.label}</span>
            <span className="font-mono-tabular text-status-good">+{formatKw(l.addedKw)}</span>
          </div>
        ))}
      </Panel>
    </div>
  );
}
