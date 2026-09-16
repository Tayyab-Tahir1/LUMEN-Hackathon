import type { components } from "@/lib/api/types";
import type { CellStateMap } from "@/lib/store/selectors";
import type { TickRecord } from "@/lib/store/ringBuffer";
import { formatKw } from "@/lib/format";

type Cell = components["schemas"]["Cell"];
type Site = components["schemas"]["Site"];

export interface HoverCardContent {
  title: string;
  tier?: string;
  rows: string[];
}

interface HoverContext {
  cellsById: Map<string, Cell>;
  sitesById: Map<string, Site>;
  tick: TickRecord | undefined;
  cellState: CellStateMap;
}

const CELL_STATE_LABEL: Record<string, string> = {
  islanded: "Islanded · essential served",
  islanded_partial: "Islanded · essential shed",
  forced_off: "T3 rotation · group on",
  dark: "Dark · unserved",
};

function cellHoverContent(cellId: string, ctx: HoverContext): HoverCardContent | null {
  const cell = ctx.cellsById.get(cellId);
  if (!cell) return null;
  const rows = [`Population ${cell.population_estimate.toLocaleString("en-US")}`];
  const tierRows = ctx.tick?.cells.filter((c) => c.cell_id === cellId) ?? [];
  if (tierRows.length) {
    const servedKw = tierRows.reduce((s, r) => s + r.essential_served_kw, 0);
    const shedKw = tierRows.reduce((s, r) => s + r.essential_shed_kw, 0);
    rows.push(`Essential ${formatKw(servedKw)} / ${formatKw(servedKw + shedKw)}`);
  }
  const state = ctx.cellState[cellId] ?? "dark";
  rows.push(CELL_STATE_LABEL[state] ?? state);
  return { title: cellId, tier: tierRows[0]?.tier, rows };
}

interface WelfareHoverDatum {
  cellId: string;
  needHelp: number;
  ok: number;
  outage: number;
  volunteerEv: number;
  total: number;
}

function welfareHoverContent(d: WelfareHoverDatum): HoverCardContent {
  const rows = [
    `Need help ${d.needHelp}`,
    `Outage ${d.outage}`,
    `OK ${d.ok}`,
    `Volunteer EV ${d.volunteerEv}`,
  ];
  return { title: `Welfare · cell ${d.cellId}`, rows };
}

function siteHoverContent(site: Site): HoverCardContent {
  const rows = [`${site.kind.replace(/_/g, " ")}`];
  if (site.backup_genset_kw) rows.push(`Backup genset ${formatKw(site.backup_genset_kw)}`);
  if (site.backup_fuel_hours) rows.push(`Fuel ${Math.round(site.backup_fuel_hours)} h`);
  rows.push(`Cell ${site.cell_id}`);
  return { title: site.name || site.kind, tier: site.tier, rows };
}

/** Hover-card content for whatever deck.gl handed back as the top-most picked object, dispatched by
 * layer id — per the interaction model in docs/design/README.md ("name, tier, 3-6 numbers"). */
export function hoverContentFor(layerId: string | undefined, object: unknown, ctx: HoverContext): HoverCardContent | null {
  if (!layerId || !object) return null;

  if (layerId === "cells") {
    const id = (object as { properties?: { id?: string } }).properties?.id;
    return id ? cellHoverContent(id, ctx) : null;
  }

  if (layerId === "sites-shelters") {
    return siteHoverContent(object as Site);
  }

  if (layerId === "welfare") {
    return welfareHoverContent(object as WelfareHoverDatum);
  }

  if (layerId === "sites-icons" || layerId === "sites-small-tier" || layerId === "sites-hit-target" || layerId === "fixed-markers") {
    const datum = object as { id: string; lon: number; lat: number };
    if (datum.id.startsWith("defence-")) {
      const cellId = datum.id.slice("defence-".length);
      return { title: "Defence site", tier: "T0D", rows: ["opaque · not shown by name", `Cell ${cellId}`] };
    }
    if (datum.id.startsWith("grid-")) {
      const name = datum.id.slice("grid-".length);
      return { title: `110 kV · ${name}`, rows: ["Grid supply point"] };
    }
    if (datum.id.startsWith("depot-")) {
      return { title: datum.id.slice("depot-".length), rows: ["Bus depot"] };
    }
    if (datum.id.startsWith("transport-")) {
      return { title: datum.id.slice("transport-".length), rows: ["Transport hub"] };
    }
    const site = ctx.sitesById.get(datum.id);
    return site ? siteHoverContent(site) : null;
  }

  return null;
}
