import { Panel } from "@/components/ui/Panel";
import { SurvivalRunwayChart, type SurvivalRunwayRow } from "@/components/charts/SurvivalRunwayChart";
import { CapacityRunwayChart, type CapacityRunwayPoint } from "@/components/charts/CapacityRunwayChart";
import { SourceRows, type SourceRow } from "@/components/console/SourceRows";
import { CapacityGapTile, type Lever } from "@/components/console/CapacityGapTile";

interface RightColumnProps {
  survivalRows: SurvivalRunwayRow[];
  horizonHours: number;
  capacityPoints: CapacityRunwayPoint[];
  nowHour: number;
  showShortfall: boolean;
  sourceRows: SourceRow[];
  gapKw: number;
  demandKw: number;
  derKw: number;
  worstHourLabel: string;
  levers: Lever[];
}

export function RightColumn({
  survivalRows,
  horizonHours,
  capacityPoints,
  nowHour,
  showShortfall,
  sourceRows,
  gapKw,
  demandKw,
  derKw,
  worstHourLabel,
  levers,
}: RightColumnProps) {
  return (
    <div className="flex w-[380px] shrink-0 flex-col gap-2 overflow-y-auto p-2">
      <Panel title="Survival runway · strict" bodyClassName="p-3">
        <SurvivalRunwayChart rows={survivalRows} horizonHours={horizonHours} />
      </Panel>
      <Panel title="Capacity runway · available vs essential" bodyClassName="flex flex-col">
        <div className="p-3 pb-0">
          <CapacityRunwayChart points={capacityPoints} nowHour={nowHour} showShortfall={showShortfall} />
        </div>
        <SourceRows rows={sourceRows} />
      </Panel>
      <CapacityGapTile gapKw={gapKw} demandKw={demandKw} derKw={derKw} worstHourLabel={worstHourLabel} levers={levers} />
    </div>
  );
}
