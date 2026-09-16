import type { EverydayEnergyModel } from "@/lib/citizen/energyModel";
import { EV_MODELS } from "@/lib/citizen/evModels";
import type { CitizenProfile } from "@/lib/citizen/profile";
import type { NearestHub } from "@/lib/citizen/nearestHub";
import { Card } from "../ui/Card";
import { CitizenAssistant } from "./CitizenAssistant";
import { CrisisActions } from "./CrisisActions";
import { CrisisEnergyCard } from "./CrisisEnergyCard";
import { HubCard } from "./HubCard";
import { OutageStrip } from "./OutageStrip";

interface AlertRow {
  alert_id: string;
  text: string;
  channel: string;
  created_at: string;
}

interface CrisisHomeProps {
  profile: CitizenProfile;
  model: EverydayEnergyModel;
  hub: NearestHub | null;
  alerts: AlertRow[];
  runId: string | null;
}

// Illustrative 2h-on/2h-off rotation over 24 "slots" -- no per-citizen rotation feed exists yet
// (see OutageStrip's docstring).
const ROTATION_BLOCKS = Array.from({ length: 24 }, (_, i) => Math.floor(i / 2) % 2 === 0);

/** Consumer home, crisis mode (citizen-crisis.png). Entered when the run's risk state >= Warning,
 * or the demo toggle in StatusHeader. */
export function CrisisHome({ profile, model, hub, alerts, runId }: CrisisHomeProps) {
  const evModel = profile.vehicle ? EV_MODELS.find((m) => m.id === profile.vehicle!.modelId) : undefined;

  return (
    <div className="flex flex-col gap-4 px-5 pb-6">
      <Card tone="crit">
        <div className="flex items-start gap-2">
          <svg width={20} height={20} viewBox="0 0 24 24" className="mt-0.5 shrink-0 text-status-crit" aria-hidden>
            <path d="M4 19h16L12 4 4 19Zm8-3v-1m0-2v-4" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <div className="text-[13.5px] leading-snug text-citizen-ink/85">
            <p className="font-semibold">City-wide outage</p>
            <p className="mt-1">
              Grid import is lost. Hospitals, water and heating are prioritised on the city&rsquo;s energy islands. Your area is on a rotation.
            </p>
          </div>
        </div>
      </Card>

      <div id="outages">
        <OutageStrip
          outageGroup={profile.outageGroup}
          onUntilLabel="On now"
          onBlocks={ROTATION_BLOCKS}
          nextOnLabel="Illustrative rotation — not your exact schedule. Lumen doesn't yet publish a per-address feed."
        />
      </div>

      <div id="ev">
        {model.evSession && evModel && evModel.v2gCapable && profile.v2g?.optIn && (
          <CrisisEnergyCard
            session={model.evSession}
            reserveSocPct={profile.v2g?.reserveSocPct ?? 30}
            dischargeKw={evModel.acKw}
            hoursSupported={model.evSession.kwh / Math.max(1, evModel.acKw)}
          />
        )}

        {model.evSession && evModel && !(evModel.v2gCapable && profile.v2g?.optIn) && (
          <Card className="text-[13.5px] text-citizen-ink/75">
            <p className="text-[11px] uppercase tracking-wide text-citizen-ink/45">Your EV</p>
            <p className="mt-0.5 font-semibold text-citizen-ink">
              {evModel.v2gCapable ? "Pre-charge to 90% before the next outage window." : "Your car can't feed power back — pre-charge it when the grid is up."}
            </p>
          </Card>
        )}
      </div>

      <HubCard hub={hub} />

      <div id="alerts">
        {alerts.length > 0 && (
          <Card>
            <p className="text-[13px] font-semibold text-citizen-ink">Alerts</p>
            <div className="mt-2 flex flex-col gap-2">
              {alerts.slice(0, 5).map((a) => (
                <div key={a.alert_id} className="border-b border-[#f1ece2] pb-2 text-[13px] text-citizen-ink/75 last:border-0">
                  {a.text}
                </div>
              ))}
            </div>
          </Card>
        )}
      </div>

      <CrisisActions profile={profile} hubId={hub?.siteId} carKwh={evModel?.batteryKwh} />

      <CitizenAssistant runId={runId} cellId={profile.cellId} />
    </div>
  );
}
