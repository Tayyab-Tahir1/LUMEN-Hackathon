"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useCityQuery } from "@/lib/api/queries";
import { useCitizenHome } from "@/lib/citizen/useCitizenHome";
import { BottomNav } from "../ui/BottomNav";
import { StatusHeader } from "./StatusHeader";
import { EverydayHome } from "./EverydayHome";
import { CrisisHome } from "./CrisisHome";

function CitizenHomeInner() {
  const router = useRouter();
  const { profile, energyModel, riskState, riskReachable, lastUpdatedIso, isOffline, hub, alerts, runId } = useCitizenHome();
  const [crisisOverride, setCrisisOverride] = useState(false);
  const { data: city } = useCityQuery("tallinn");

  useEffect(() => {
    if (profile === null) router.replace("/citizen/start");
  }, [profile, router]);

  if (!profile || !energyModel) {
    return <main className="flex flex-1 items-center justify-center text-[14px] text-citizen-ink/50">Loading your home…</main>;
  }

  const districtName = city?.districts.find((d) => d.id === profile.districtId)?.name ?? profile.districtId;
  const inCrisis = crisisOverride || riskState === "warning" || riskState === "readiness" || riskState === "emergency";

  return (
    <>
      <StatusHeader
        name={profile.name.split(" ")[0]}
        district={districtName}
        riskState={!riskReachable ? "watch" : inCrisis ? "emergency" : riskState}
        crisisOverride={crisisOverride}
        // S7 fix round item 18: a run linked but unreachable is shown explicitly, not silently
        // rendered as a calm "normal" city.
        statusLabel={!riskReachable ? "Can't reach Lumen" : crisisOverride ? "Emergency (demo)" : undefined}
        onToggleCrisis={() => setCrisisOverride((v) => !v)}
      />
      <div className="mt-4 flex-1">
        {inCrisis ? (
          <CrisisHome profile={profile} model={energyModel} hub={hub} alerts={alerts} runId={runId} />
        ) : (
          <EverydayHome profile={profile} model={energyModel} isOffline={isOffline} lastUpdatedIso={lastUpdatedIso} alerts={alerts} />
        )}
      </div>
      <BottomNav />
    </>
  );
}

/** `/citizen/home`: everyday mode by default, crisis mode auto (risk state >= Warning) or via the
 * header's demo toggle (docs/briefs/S7-lumen-web.md item 3). Wrapped in Suspense because
 * `useCitizenHome` reads `useSearchParams` (the `?run=` link). */
export function CitizenHomeScreen() {
  return (
    <Suspense fallback={<main className="flex flex-1 items-center justify-center text-[14px] text-citizen-ink/50">Loading…</main>}>
      <CitizenHomeInner />
    </Suspense>
  );
}
