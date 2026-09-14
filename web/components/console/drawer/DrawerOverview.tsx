import type { components } from "@/lib/api/types";
import { formatKw } from "@/lib/format";

type Cell = components["schemas"]["Cell"];
type Site = components["schemas"]["Site"];

export function CellOverview({ cell, servedKw, shedKw, state }: { cell: Cell; servedKw: number; shedKw: number; state: string }) {
  return (
    <dl className="flex flex-col gap-2">
      <Row label="District" value={cell.district_id} />
      <Row label="Group" value={cell.group_id} />
      <Row label="Population" value={cell.population_estimate.toLocaleString("en-US")} />
      <Row label="State" value={state} />
      <Row label="Essential served / total" value={`${formatKw(servedKw)} / ${formatKw(servedKw + shedKw)}`} />
    </dl>
  );
}

export function SiteOverview({ site }: { site: Site }) {
  return (
    <dl className="flex flex-col gap-2">
      <Row label="Kind" value={site.kind.replace(/_/g, " ")} />
      <Row label="Tier" value={site.tier} />
      <Row label="Cell" value={site.cell_id} />
      {site.backup_genset_kw != null && <Row label="Backup genset" value={formatKw(site.backup_genset_kw)} />}
      {site.backup_fuel_hours != null && <Row label="Backup fuel" value={`${Math.round(site.backup_fuel_hours)} h`} />}
    </dl>
  );
}

export function FeederOverview({ a, b, capKw, energised }: { a: string; b: string; capKw: number; energised: boolean }) {
  return (
    <dl className="flex flex-col gap-2">
      <Row label="Between" value={`${a} ↔ ${b}`} />
      <Row label="Capacity" value={formatKw(capKw)} />
      <Row label="State" value={energised ? "energised" : "de-energised"} />
    </dl>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-2">
      <dt className="text-console-ink-3">{label}</dt>
      <dd className="font-mono-tabular text-console-ink">{value}</dd>
    </div>
  );
}
