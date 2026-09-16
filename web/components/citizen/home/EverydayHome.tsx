import type { EverydayEnergyModel } from "@/lib/citizen/energyModel";
import { projectedMonthlyBillEur, shiftableOffPeakSavingsEur } from "@/lib/citizen/energyModel";
import { EV_MODELS } from "@/lib/citizen/evModels";
import type { CitizenProfile } from "@/lib/citizen/profile";
import { Card } from "../ui/Card";
import { EnergyShareCard } from "./EnergyShareCard";
import { ImpactTiles } from "./ImpactTiles";
import { PriceStrip } from "./PriceStrip";
import { UsageChart } from "./UsageChart";

interface EverydayHomeProps {
  profile: CitizenProfile;
  model: EverydayEnergyModel;
  isOffline: boolean;
  lastUpdatedIso: string | null;
}

const SHIFT_TIP_KWH = 3;

/** Consumer home, everyday mode (citizen-everyday.png): status card is rendered by the caller
 * (StatusHeader) — this is everything below it. */
export function EverydayHome({ profile, model, isOffline, lastUpdatedIso }: EverydayHomeProps) {
  const evModel = profile.vehicle ? EV_MODELS.find((m) => m.id === profile.vehicle!.modelId) : undefined;
  const currentHour = new Date().getHours();
  const monthlySavings = shiftableOffPeakSavingsEur(model, SHIFT_TIP_KWH);
  const totalConsumedKwh = model.consumptionKwhByHour.reduce((a, b) => a + b, 0);
  const totalExportedKwh = model.pvProductionKwhByHour?.reduce((a, b) => a + b, 0) ?? 0;

  return (
    <div className="flex flex-col gap-4 px-5 pb-6">
      {isOffline && (
        <Card tone="warn" className="text-[12.5px] text-citizen-ink/70">
          Offline — showing the last data from {lastUpdatedIso ? new Date(lastUpdatedIso).toLocaleString() : "an earlier visit"}.
        </Card>
      )}

      {model.evSession && evModel && (
        <div id="ev">
          <EnergyShareCard session={model.evSession} reserveSocPct={profile.v2g?.reserveSocPct ?? 30} vehicleLabel={`${evModel.make} ${evModel.model} · ${evModel.batteryKwh} kWh`} />
        </div>
      )}

      <Card>
        <PriceStrip priceEurPerMwhByHour={model.priceEurPerMwhByHour} currentHour={currentHour} />
      </Card>

      <Card>
        <UsageChart
          kwhByHour={model.consumptionKwhByHour}
          tip={`Shift ${SHIFT_TIP_KWH} kWh from peak hours to after 22:00 and save about €${monthlySavings.toFixed(0)} a month.`}
        />
      </Card>

      <ImpactTiles co2AvoidedKgToday={model.co2AvoidedKgToday} projectedBillEur={projectedMonthlyBillEur(model)} />

      <Card className="flex items-center justify-between text-[13px] text-citizen-ink/60">
        <span>Consumption today</span>
        <span className="font-mono-tabular font-medium text-citizen-ink">{totalConsumedKwh.toFixed(1)} kWh</span>
      </Card>
      {model.pvProductionKwhByHour && (
        <Card className="flex items-center justify-between text-[13px] text-citizen-ink/60">
          <span>Exported today</span>
          <span className="font-mono-tabular font-medium text-citizen-ink">
            {totalExportedKwh.toFixed(1)} kWh · €{model.exportEarningsEur.toFixed(2)}
          </span>
        </Card>
      )}
    </div>
  );
}
