import type { EverydayEnergyModel } from "@/lib/citizen/energyModel";
import { projectedMonthlyBillEur, shiftableOffPeakSavingsEur } from "@/lib/citizen/energyModel";
import { projectedMonthlyBill, pvForecastBand, shiftTipKwh } from "@/lib/citizen/everydayView";
import { EV_MODELS } from "@/lib/citizen/evModels";
import type { CitizenProfile } from "@/lib/citizen/profile";
import { Card } from "../ui/Card";
import { EnergyShareCard } from "./EnergyShareCard";
import { ImpactTiles } from "./ImpactTiles";
import { MyEvTab } from "./MyEvTab";
import { AlertsTab } from "./AlertsTab";
import { PvForecastCard } from "./PvForecastCard";
import { WeekOnWeekBars } from "./WeekOnWeekBars";
import { PriceStrip } from "./PriceStrip";
import { UsageChart } from "./UsageChart";

interface AlertRow {
  alert_id: string;
  text: string;
  channel: string;
  segment: string;
  created_at: string;
}

interface EverydayHomeProps {
  profile: CitizenProfile;
  model: EverydayEnergyModel;
  isOffline: boolean;
  lastUpdatedIso: string | null;
  alerts: AlertRow[];
}

/** Consumer home, everyday mode (citizen-everyday.png): status card is rendered by the caller
 * (StatusHeader) — this is everything below it. S8 polish (docs/briefs/S8-lumen-web.md item 6): a
 * real "shift X kWh" tip and CO2/bill figures from the new persona fields (`model.extras`, real
 * when `model` came from a live persona response — see `energyModel.ts`), PV forecast +
 * week-on-week for prosumers, My EV and Alerts as in-page tabs (`#ev`/`#alerts`, matching
 * `BottomNav.tsx`'s existing anchor links). */
export function EverydayHome({ profile, model, isOffline, lastUpdatedIso, alerts }: EverydayHomeProps) {
  const evModel = profile.vehicle ? EV_MODELS.find((m) => m.id === profile.vehicle!.modelId) : undefined;
  const currentHour = new Date().getHours();
  const hasPv = model.pvProductionKwhByHour != null;
  const extras = model.extras;
  const shiftKwh = shiftTipKwh(model.consumptionKwhByHour);
  const monthlySavings = shiftableOffPeakSavingsEur(model, shiftKwh);
  const totalConsumedKwh = model.consumptionKwhByHour.reduce((a, b) => a + b, 0);
  const totalExportedKwh = model.pvProductionKwhByHour?.reduce((a, b) => a + b, 0) ?? 0;
  const avgPriceEurPerMwh = model.priceEurPerMwhByHour.reduce((a, b) => a + b, 0) / (model.priceEurPerMwhByHour.length || 1);
  const projectedBillEur = avgPriceEurPerMwh > 0 ? projectedMonthlyBill(extras.week_on_week, avgPriceEurPerMwh) : projectedMonthlyBillEur(model);

  return (
    <div className="flex flex-col gap-4 px-5 pb-6">
      {isOffline && (
        <Card tone="warn" className="text-[12.5px] text-citizen-ink/70">
          Offline — showing the last data from {lastUpdatedIso ? new Date(lastUpdatedIso).toLocaleString() : "an earlier visit"}.
        </Card>
      )}

      <div id="ev" className="flex flex-col gap-3">
        {model.evSession && evModel && (
          <EnergyShareCard session={model.evSession} reserveSocPct={profile.v2g?.reserveSocPct ?? 30} vehicleLabel={`${evModel.make} ${evModel.model} · ${evModel.batteryKwh} kWh`} />
        )}
        {model.evSession && (
          <MyEvTab session={model.evSession} vehicleLabel={evModel ? `${evModel.make} ${evModel.model}` : null} />
        )}
      </div>

      <Card>
        <PriceStrip priceEurPerMwhByHour={model.priceEurPerMwhByHour} currentHour={currentHour} />
      </Card>

      <Card>
        <UsageChart
          kwhByHour={model.consumptionKwhByHour}
          tip={`Shift ${shiftKwh} kWh from peak hours to after 22:00 and save about €${monthlySavings.toFixed(0)} a month.`}
        />
      </Card>

      <ImpactTiles
        co2AvoidedKgToday={model.co2AvoidedKgToday}
        projectedBillEur={projectedBillEur}
        currentCarbonGPerKwh={extras.carbon_g_per_kwh_by_hour[currentHour % 24]}
      />

      {hasPv && <PvForecastCard band={pvForecastBand(extras.pv_forecast_kw ?? null)} />}
      <WeekOnWeekBars weekOnWeek={extras.week_on_week} />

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

      <div id="alerts">
        <AlertsTab alerts={alerts} />
      </div>
    </div>
  );
}
