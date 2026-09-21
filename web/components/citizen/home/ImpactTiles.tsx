import { GRID_CARBON_INTENSITY_KG_PER_KWH } from "@/lib/citizen/energyModel";
import { Card } from "../ui/Card";

interface ImpactTilesProps {
  co2AvoidedKgToday: number;
  projectedBillEur: number;
  /** Hourly grid carbon intensity at this moment (S8 everyday-mode data, `carbon_g_per_kwh_by_hour`)
   * — shown instead of the flat `GRID_CARBON_INTENSITY_KG_PER_KWH` constant once available. */
  currentCarbonGPerKwh?: number;
}

/** CO2 avoided + projected bill two-tile row (citizen-everyday.png). */
export function ImpactTiles({ co2AvoidedKgToday, projectedBillEur, currentCarbonGPerKwh }: ImpactTilesProps) {
  const carbonGPerKwh = currentCarbonGPerKwh ?? GRID_CARBON_INTENSITY_KG_PER_KWH * 1000;
  return (
    <div className="grid grid-cols-2 gap-3">
      <Card>
        <span className="block text-[11px] uppercase tracking-wide text-citizen-ink/45">CO₂ avoided</span>
        <span className="mt-1 block font-mono-tabular text-[24px] font-semibold text-citizen-ink">
          {co2AvoidedKgToday.toFixed(0)} <span className="text-[13px] font-normal text-citizen-ink/50">kg</span>
        </span>
        <span className="mt-1 block text-[12px] text-citizen-ink/50">
          today · grid {carbonGPerKwh.toFixed(0)} g/kWh {currentCarbonGPerKwh != null ? "now" : ""}
        </span>
      </Card>
      <Card>
        <span className="block text-[11px] uppercase tracking-wide text-citizen-ink/45">Projected bill</span>
        <span className="mt-1 block font-mono-tabular text-[24px] font-semibold text-citizen-ink">€{projectedBillEur.toFixed(0)}</span>
        <span className="mt-1 block text-[12px] text-citizen-ink/50">this month</span>
      </Card>
    </div>
  );
}
