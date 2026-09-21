"""Turning one live tick into the `TickRecord` the console already reads (docs/LIVE.md §5).

A live session must emit exactly the same record stream a batch run does, or none of the existing
web console works against it. For `SimulatedPlant` that is free -- the Stepper builds the record
itself. For a replay or a live gateway there is no Stepper, so this module runs the *same* public
engine functions in the *same* order the Stepper's post-decision block does
(`engine/stepper.py:run`, from `dispatch_gensets` to `build_tick_record`) over the estimated state.

This is a real duplication of ~30 lines of wiring, and it is deliberate: the alternative is
editing `stepper.py`, which is another worker's file this sprint. docs/LIVE.md §7 lists the
one-method refactor (`Stepper.dispatch_once`) that deletes this module's body.

In `shadow` and `advisory` modes what it computes is a *counterfactual*: the twin's evaluation of
"what would have happened had the plant done what Lumen said". That is the number shadow mode
exists to produce, and the record carries it in the same fields a real dispatch would.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.engine.der_dynamics import genset_runtime
from lumen_sim.engine.der_sources import genset_sources, storage_sources
from lumen_sim.engine.kpi import RunTotals
from lumen_sim.engine.records import TickRecord, build_tick_record
from lumen_sim.engine.state import Actions, SimState
from lumen_sim.engine.stepper import STORAGE_ETA_CHARGE, STORAGE_ETA_DISCHARGE
from lumen_sim.engine.storage_ops import apply_charging, deplete_sources, with_autonomous_backup
from lumen_sim.engine.tick_dispatch import dispatch_tick
from lumen_sim.plant.port import PlantSnapshot
from lumen_sim.plant.twin import TwinPrior

__all__ = ["DerLedger", "build_live_tick_record"]


@dataclass
class DerLedger:
    """The DER energy the live session is tracking between ticks (what the Stepper owns in a run)."""

    energy_kwh: dict[str, float] = field(default_factory=dict)
    fuel_kwh: dict[str, float] = field(default_factory=dict)
    capacity_kwh: dict[str, float] = field(default_factory=dict)
    genset_on: dict[str, bool] = field(default_factory=dict)

    @classmethod
    def from_twin(cls, twin: TwinPrior) -> DerLedger:
        return cls(
            energy_kwh=twin.initial_energy_kwh(),
            fuel_kwh=twin.initial_fuel_kwh(),
            capacity_kwh=twin.capacity_kwh(),
        )


def build_live_tick_record(
    *,
    twin: TwinPrior,
    snapshot: PlantSnapshot,
    actions: Actions,
    ledger: DerLedger,
    tick_time: datetime,
    risk: dict[str, float] | None = None,
    activated_shelter_ids: frozenset[str] = frozenset(),
    charger_fleets: tuple[ChargerFleet, ...] = (),
) -> TickRecord:
    """Dispatch the estimated state under `actions`, integrate the DER, and build the record.

    Mutates `ledger` in place -- pack energy falls and fuel burns exactly as they do in a batch
    run, so a live session's SoC trajectory is continuous across ticks.
    """
    state: SimState = snapshot.state
    fleet = twin.ctx.fleet
    all_cell_ids = twin.all_cell_ids
    totals = RunTotals.empty()  # discarded: a live session's KPIs are computed from the records

    dispatch_gensets = tuple(
        genset_runtime(g, ledger.fuel_kwh.get(g.id, 0.0), actions.genset_on.get(g.id, False))
        for g in fleet.gensets
    )
    dark_cells = (all_cell_ids - state.energised_cells) | (
        frozenset() if actions.tier_exempt else actions.forced_off_cells
    )
    setpoints = with_autonomous_backup(
        actions.der_setpoints_kw,
        state.der.batteries,
        frozenset(b.id for b in fleet.batteries),
        dark_cells,
    )
    sources = genset_sources(dispatch_gensets, actions.genset_level_kw) + storage_sources(
        state.der.ev_clusters, state.der.batteries, setpoints, STORAGE_ETA_DISCHARGE
    )
    host_by_asset = twin.host_by_asset()
    site_local = actions.islanding_mode == "site_local"
    dispatch = dispatch_tick(
        all_cell_ids=all_cell_ids,
        edges=twin.city.edges,
        damaged_edges=state.damaged_edges,
        demand_by_cell=state.demand_by_cell,
        hazard_energised=state.energised_cells,
        actions=actions,
        sources=sources,
        host_loads=(
            twin.host_loads(
                frozenset(host_by_asset.values()), state.tick, state.weather_now_c,
                activated_shelter_ids,
            )
            if site_local
            else {}
        ),
        host_by_asset=host_by_asset,
        grid_import_cap_kw=state.grid_import_cap_kw,
        tick=state.tick,
    )
    deplete_sources(
        dispatch.produced_by_asset, sources, ledger.fuel_kwh, ledger.energy_kwh,
        {c.id: c.fleet_type for c in fleet.ev_clusters}, totals,
    )
    charged_kw = apply_charging(
        setpoints, state.der, all_cell_ids - dark_cells, ledger.energy_kwh, ledger.capacity_kwh,
        STORAGE_ETA_CHARGE, totals,
    )
    ledger.genset_on = {g.id: g.on for g in dispatch_gensets}

    return build_tick_record(
        tick=state.tick,
        timestamp=tick_time,
        temperature_c=state.weather_now_c,
        energised_cells=state.energised_cells,
        damaged_edges=state.damaged_edges,
        islands=dispatch.islands,
        cell_district_id=twin.cell_district_id(),
        results=dispatch.results,
        actions=actions,
        ev_clusters=fleet.ev_clusters,
        batteries=fleet.batteries,
        gensets=fleet.gensets,
        genset_on=ledger.genset_on,
        setpoints_kw=setpoints,
        energy_kwh_by_storage_id=ledger.energy_kwh,
        fuel_kwh_by_genset_id=ledger.fuel_kwh,
        produced_by_asset=dispatch.produced_by_asset,
        charged_kw_by_asset=charged_kw,
        charger_fleets=tuple(
            fleet_.commanded(
                charged_kw.get(fleet_.cluster_id, 0.0)
                - dispatch.produced_by_asset.get(fleet_.cluster_id, 0.0)
            )
            for fleet_ in charger_fleets
        ),
        import_cap_shed_kw=dispatch.import_cap_shed_kw,
        risk=risk,
        activated_shelter_ids=activated_shelter_ids,
        sources=sources,
    )
