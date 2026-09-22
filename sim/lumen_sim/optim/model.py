"""The rolling-horizon dispatch MILP: build it from an `OptimProblem`, solve it with HiGHS.

Full formulation, symbol table and assumptions live in docs/MODEL.md. In one paragraph: for every
cell, tier and tick the model chooses how much essential and comfort load to serve; a binary
indicator marks a tier as *survived* in a cell only when its whole essential demand is met, and
the tier weights (1000/1000/100/10/1/0.1) make that indicator near-lexicographic. Supply comes
from grid import (energised cells only, under a city-wide cap), gensets (on/off binary, minimum
load, fuel budget), curtailable PV, and storage -- EV clusters and batteries sharing one SoC
recursion taken from the LP-EMS formulation (Tahir, eq. (3)-(4)) with a reserve floor, per-tick
availability and a cold extraction factor added. Signed feeder flows move power between cells
inside their capacity, and each island needs a grid-forming source rated at 5 % of its load.

Variables are named by a sanitised, CRC-suffixed form of the asset or cell id (`structure.sid`), never by
position, so a warm start from the previous tick maps onto the right asset even when the asset set
changes between ticks (S3-fixes H5).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import pulp

from lumen_sim.domain import Tier
from lumen_sim.optim.problem import OptimProblem, OptimSolution
from lumen_sim.optim.solver import build_solver
from lumen_sim.optim.structure import grid_forming_islands, merge_ties, sid

logger = logging.getLogger(__name__)
_MIN_EXTRACTION = 1e-6


@dataclass
class _Vars:
    """Every decision variable, keyed exactly as `OptimSolution` reports it."""

    served_e: dict[tuple[str, Tier, int], pulp.LpVariable]
    served_c: dict[tuple[str, Tier, int], pulp.LpVariable]
    indicator: dict[tuple[str, Tier, int], pulp.LpVariable]
    charge: dict[tuple[str, int], pulp.LpVariable]
    discharge: dict[tuple[str, int], pulp.LpVariable]
    energy: dict[tuple[str, int], pulp.LpVariable]
    genset_kw: dict[tuple[str, int], pulp.LpVariable]
    genset_on: dict[tuple[str, int], pulp.LpVariable]
    pv_kw: dict[tuple[str, int], pulp.LpVariable]
    grid_kw: dict[tuple[str, int], pulp.LpVariable]
    flow_kw: dict[tuple[tuple[str, str], int], pulp.LpVariable]
    spill_kw: dict[tuple[str, int], pulp.LpVariable]


_DemandIndex = dict[tuple[str, Tier], tuple[tuple[float, ...], tuple[float, ...]]]


def _demand_index(problem: OptimProblem) -> _DemandIndex:
    """`(cell, tier) -> (essential kW per tick, comfort kW per tick)`."""
    return {(load.cell_id, load.tier): (load.essential_kw, load.comfort_kw) for load in problem.loads}


def build_model(problem: OptimProblem) -> tuple[pulp.LpProblem, _Vars]:
    """Assembles the MILP. Variable names come from `structure.sid`; constraint names use positions, which
    nothing outside one build ever reads."""
    model = pulp.LpProblem("lumen_dispatch", pulp.LpMaximize)
    binary_horizon = problem.binary_horizon()
    cell_tag = {cell: sid(cell) for cell in problem.cells}
    cell_index = {cell: i for i, cell in enumerate(problem.cells)}
    demand = _demand_index(problem)
    ties = merge_ties(problem)
    weights = problem.weights

    variables = _Vars({}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {})
    objective: list[tuple[pulp.LpVariable, float]] = []  # (variable, coefficient)

    _add_load_variables(problem, model, variables, objective, demand, cell_tag, binary_horizon)
    _add_storage_variables(problem, model, variables, objective)
    _add_genset_variables(problem, model, variables, objective, binary_horizon)
    _add_pv_variables(problem, model, variables)
    _add_grid_and_flow_variables(problem, model, variables, objective, cell_tag, demand, ties)

    for cell in problem.cells:
        for tick in range(problem.n_ticks):
            spill = model.add_variable(f"spill_{cell_tag[cell]}_{tick}", lowBound=0)
            variables.spill_kw[(cell, tick)] = spill
            objective.append((spill, -weights.c_spill * problem.dt_at(tick)))

    _add_balance_constraints(problem, model, variables, demand, cell_index, ties)
    _add_grid_forming_constraints(problem, model, variables, demand)

    model += pulp.LpAffineExpression(objective)
    return model, variables


def _row(terms: list[tuple[pulp.LpVariable, float]], sense: int, rhs: float, name: str) -> pulp.LpConstraint:
    """A constraint built straight from (variable, coefficient) pairs. pulp's operator overloading
    allocates an intermediate expression per term, which dominated a full-city build (M1)."""
    return pulp.LpConstraint(pulp.LpAffineExpression(terms), sense=sense, rhs=rhs, name=name)


def _add_load_variables(problem, model, variables, objective, demand, cell_tag, binary_horizon) -> None:
    """Served essential/comfort plus the survival indicator, and their objective terms."""
    weights = problem.weights
    for (cell, tier), (essential, comfort) in demand.items():
        tag = f"{cell_tag[cell]}_{tier.value}"
        weight = weights.weight(tier)
        for tick in range(problem.n_ticks):
            dt = problem.dt_at(tick)
            e_demand, c_demand = essential[tick], comfort[tick]
            served_e = model.add_variable(f"yE_{tag}_{tick}", lowBound=0, upBound=e_demand)
            served_c = model.add_variable(f"yC_{tag}_{tick}", lowBound=0, upBound=c_demand)
            variables.served_e[(cell, tier, tick)] = served_e
            variables.served_c[(cell, tier, tick)] = served_c
            # -c_shed * (D^E - y^E) differs from +c_shed * y^E by a constant, so the linear
            # shed penalty is written as a credit on what is served (see docs/MODEL.md).
            objective.append((served_e, weights.c_shed * weight * dt))
            objective.append((served_c, weights.comfort_epsilon * weight * dt))
            if e_demand <= 0:
                continue
            category = "Binary" if tick < binary_horizon else "Continuous"
            indicator = model.add_variable(
                f"z_{tag}_{tick}", lowBound=0, upBound=1, cat=category
            )
            variables.indicator[(cell, tier, tick)] = indicator
            objective.append((indicator, weight * e_demand * dt))


def _add_storage_variables(problem, model, variables, objective) -> None:
    """Charge/discharge power, the SoC recursion, reserve floor and departure constraints.

    Delivering `p` kW for `dt` hours drains `p dt / (eta_dis f_t)` kWh, where `f_t` is the cold
    extraction factor (docs/MODEL.md §4.2). The energy ceiling at a tick is relaxed to the level the
    pack cannot get below in time even at full discharge (H1): a ceiling that falls faster than
    discharge can follow would otherwise make the whole tick infeasible.
    """
    c_deg = problem.weights.c_deg
    for index, storage in enumerate(problem.storages):
        tag = sid(storage.id)
        opening = max(storage.energy_kwh_0, storage.reserve_kwh)
        if storage.energy_kwh_0 < storage.reserve_kwh:
            logger.info(
                "storage %s opens at %.1f kWh, below its %.1f kWh reserve; clamped up to the reserve",
                storage.id, storage.energy_kwh_0, storage.reserve_kwh,
            )
        previous_energy = None
        unavoidable_kwh = opening
        for tick in range(problem.n_ticks):
            dt = problem.dt_at(tick)
            extraction = max(_MIN_EXTRACTION, storage.extraction_at(tick))
            unavoidable_kwh -= storage.p_discharge_kw[tick] * dt / (storage.eta_discharge * extraction)
            upper_kwh = max(storage.reserve_kwh, storage.usable_kwh[tick], unavoidable_kwh)
            charge = model.add_variable(f"pch_{tag}_{tick}", lowBound=0, upBound=storage.p_charge_kw[tick])
            discharge = model.add_variable(
                f"pdis_{tag}_{tick}", lowBound=0, upBound=storage.p_discharge_kw[tick]
            )
            energy = model.add_variable(f"e_{tag}_{tick}", lowBound=storage.reserve_kwh, upBound=upper_kwh)
            variables.charge[(storage.id, tick)] = charge
            variables.discharge[(storage.id, tick)] = discharge
            variables.energy[(storage.id, tick)] = energy

            # e_t - e_{t-1} - eta_ch p_ch dt + p_dis dt / (eta_dis f_t) = 0 (e_{-1} = opening)
            terms = [
                (energy, 1.0),
                (charge, -storage.eta_charge * dt),
                (discharge, dt / (storage.eta_discharge * extraction)),
            ]
            if previous_energy is not None:
                terms.append((previous_energy, -1.0))
            rhs = 0.0 if previous_energy is not None else opening
            model += _row(terms, pulp.LpConstraintEQ, rhs, f"soc_{index}_{tick}")
            floor_kwh = storage.departure_min_kwh.get(tick)
            if floor_kwh is not None:
                model += energy >= min(floor_kwh, upper_kwh), f"departure_{index}_{tick}"
            objective.append((charge, -c_deg * dt))
            objective.append((discharge, -c_deg * dt))
            previous_energy = energy


def _add_genset_variables(problem, model, variables, objective, binary_horizon) -> None:
    """On/off commitment, the minimum-load band when committed, and the fuel energy budget."""
    c_fuel = problem.weights.c_fuel
    for index, genset in enumerate(problem.gensets):
        tag = sid(genset.id)
        produced = []
        for tick in range(problem.n_ticks):
            dt = problem.dt_at(tick)
            category = "Binary" if tick < binary_horizon else "Continuous"
            on = model.add_variable(f"u_{tag}_{tick}", lowBound=0, upBound=1, cat=category)
            power = model.add_variable(f"pg_{tag}_{tick}", lowBound=0, upBound=genset.kw)
            variables.genset_on[(genset.id, tick)] = on
            variables.genset_kw[(genset.id, tick)] = power
            model += power <= genset.kw * on, f"gmax_{index}_{tick}"
            model += power >= genset.min_load_frac * genset.kw * on, f"gmin_{index}_{tick}"
            if genset.grid_parallel_max_kw is not None and genset.cell_id in problem.energised_at(tick):
                # grid-parallel: offsets its host site's load, never exports (docs/MODEL.md §4.3a)
                limit = max(0.0, genset.grid_parallel_max_kw[tick])
                model += power <= limit, f"gpar_{index}_{tick}"
            objective.append((power, -c_fuel * dt))
            produced.append((power, dt))
        if produced:
            model += _row(produced, pulp.LpConstraintLE, genset.fuel_kwh, f"fuel_{index}")


def _add_pv_variables(problem, model, variables) -> None:
    """PV output is free and bounded above by the forecast; the gap is curtailment."""
    for pv in problem.pvs:
        tag = sid(pv.id)
        for tick in range(problem.n_ticks):
            variables.pv_kw[(pv.id, tick)] = model.add_variable(
                f"ppv_{tag}_{tick}", lowBound=0, upBound=max(0.0, pv.forecast_kw[tick])
            )


def _add_grid_and_flow_variables(problem, model, variables, objective, cell_tag, demand, ties) -> None:
    """Grid import (energised cells only, city-wide cap) and signed feeder flows.

    An energised cell's import bound covers charging as well as load (H2): bounding it by load alone
    made pre-charging ahead of a forecast outage structurally impossible.
    """
    c_import = problem.weights.c_import
    for tick in range(problem.n_ticks):
        dt = problem.dt_at(tick)
        cap = problem.import_cap_at(tick)
        energised = problem.energised_at(tick)
        if cap is None:
            per_cell_cap = sum(e[tick] + c[tick] for e, c in demand.values()) + sum(
                storage.p_charge_kw[tick] for storage in problem.storages
            )
        else:
            per_cell_cap = cap
        imports = []
        for cell in problem.cells:
            upper = per_cell_cap if cell in energised else 0.0
            grid = model.add_variable(f"g_{cell_tag[cell]}_{tick}", lowBound=0, upBound=max(0.0, upper))
            variables.grid_kw[(cell, tick)] = grid
            imports.append(grid)
            objective.append((grid, -c_import * dt))
        if cap is not None:
            model += pulp.lpSum(imports) <= cap, f"import_cap_{tick}"

    for tie in ties:
        tag = f"{sid(tie.a)}_{sid(tie.b)}"
        for tick in range(problem.n_ticks):
            bound = tie.cap_kw[tick]
            variables.flow_kw[((tie.a, tie.b), tick)] = model.add_variable(
                f"f_{tag}_{tick}", lowBound=-bound, upBound=bound
            )


def _add_balance_constraints(problem, model, variables, demand, cell_index, ties) -> None:
    """Power balance per cell per tick: everything in equals everything served plus spill.

    Ties are grouped by endpoint once (M1); scanning every edge for every cell and tick made this
    the dominant cost of a full-city build.
    """
    tiers_by_cell: dict[str, list[Tier]] = {}
    for cell, tier in demand:
        tiers_by_cell.setdefault(cell, []).append(tier)
    storages_by_cell = _by_cell(problem.storages)
    gensets_by_cell = _by_cell(problem.gensets)
    pvs_by_cell = _by_cell(problem.pvs)
    inflow: dict[str, list[tuple[str, str]]] = {}
    outflow: dict[str, list[tuple[str, str]]] = {}
    for tie in ties:
        inflow.setdefault(tie.b, []).append((tie.a, tie.b))
        outflow.setdefault(tie.a, []).append((tie.a, tie.b))

    for cell in problem.cells:
        for tick in range(problem.n_ticks):
            # supply - served - spill = 0
            terms = [(variables.grid_kw[(cell, tick)], 1.0), (variables.spill_kw[(cell, tick)], -1.0)]
            for storage in storages_by_cell.get(cell, ()):
                terms.append((variables.discharge[(storage.id, tick)], 1.0))
                terms.append((variables.charge[(storage.id, tick)], -1.0))
            terms.extend((variables.genset_kw[(g.id, tick)], 1.0) for g in gensets_by_cell.get(cell, ()))
            terms.extend((variables.pv_kw[(pv.id, tick)], 1.0) for pv in pvs_by_cell.get(cell, ()))
            terms.extend((variables.flow_kw[(key, tick)], 1.0) for key in inflow.get(cell, ()))
            terms.extend((variables.flow_kw[(key, tick)], -1.0) for key in outflow.get(cell, ()))
            for tier in tiers_by_cell.get(cell, ()):
                terms.append((variables.served_e[(cell, tier, tick)], -1.0))
                terms.append((variables.served_c[(cell, tier, tick)], -1.0))
            model += _row(terms, pulp.LpConstraintEQ, 0.0, f"balance_{cell_index[cell]}_{tick}")
            for tier in tiers_by_cell.get(cell, ()):
                indicator = variables.indicator.get((cell, tier, tick))
                if indicator is None:
                    continue
                essential_demand = demand[(cell, tier)][0][tick]
                model += _row(
                    [(variables.served_e[(cell, tier, tick)], 1.0), (indicator, -essential_demand)],
                    pulp.LpConstraintGE, 0.0, f"survive_{cell_index[cell]}_{tier.value}_{tick}",
                )


def _add_grid_forming_constraints(problem, model, variables, demand) -> None:
    """Each self-supplied island needs a former (genset commitment or storage export) rated at
    `grid_forming_fraction` of the load it carries; PV inverters are grid-following."""
    fraction = problem.weights.grid_forming_fraction
    if fraction <= 0:
        return
    gensets_by_cell = _by_cell(problem.gensets)
    storages_by_cell = _by_cell(problem.storages)
    tiers_by_cell: dict[str, list[Tier]] = {}
    for cell, tier in demand:
        tiers_by_cell.setdefault(cell, []).append(tier)

    islands_by_topology: dict[tuple, tuple[frozenset[str], ...]] = {}
    for tick in range(problem.n_ticks):
        # the rolling horizon holds energisation and edge state constant, so this is usually one
        # connected-components pass for the whole horizon rather than one per tick
        topology = (problem.energised_at(tick), tuple(edge.usable[tick] for edge in problem.edges))
        if topology not in islands_by_topology:
            islands_by_topology[topology] = grid_forming_islands(problem, tick)
        for island_index, island in enumerate(islands_by_topology[topology]):
            forming = []
            served = []
            for cell in sorted(island):
                for genset in gensets_by_cell.get(cell, ()):
                    forming.append(genset.kw * variables.genset_on[(genset.id, tick)])
                for storage in storages_by_cell.get(cell, ()):
                    forming.append(variables.discharge[(storage.id, tick)])
                for tier in tiers_by_cell.get(cell, ()):
                    served.append(variables.served_e[(cell, tier, tick)])
                    served.append(variables.served_c[(cell, tier, tick)])
            if not served:
                continue
            model += (
                pulp.lpSum(forming) >= fraction * pulp.lpSum(served),
                f"grid_forming_{island_index}_{tick}",
            )


def _by_cell(assets) -> dict[str, list]:
    grouped: dict[str, list] = {}
    for asset in assets:
        grouped.setdefault(asset.cell_id, []).append(asset)
    return grouped


def _value(variable, default: float = 0.0) -> float:
    raw = variable.value()
    return default if raw is None else float(raw)


def solve_dispatch(
    problem: OptimProblem,
    time_limit_s: float = 2.0,
    mip_gap: float = 0.01,
    warm_start: dict[str, float] | None = None,
    collect_warm_start: bool = True,
) -> OptimSolution:
    """Builds and solves the MILP, returning the schedule plus (optionally) a warm start for the next
    tick -- materialising it walks every variable, so a caller that will not use it can skip it."""
    model, variables = build_model(problem)
    solver = build_solver(time_limit_s, mip_gap, warm_start)
    started = time.perf_counter()
    model.solve(solver)
    solve_seconds = time.perf_counter() - started

    return OptimSolution(
        status=solver.status_name,
        objective=_objective_value(model),
        solve_seconds=solve_seconds,
        served_essential_kw={k: _value(v) for k, v in variables.served_e.items()},
        served_comfort_kw={k: _value(v) for k, v in variables.served_c.items()},
        essential_indicator={k: int(round(_value(v))) for k, v in variables.indicator.items()},
        storage_charge_kw={k: _value(v) for k, v in variables.charge.items()},
        storage_discharge_kw={k: _value(v) for k, v in variables.discharge.items()},
        storage_energy_kwh={k: _value(v) for k, v in variables.energy.items()},
        genset_kw={k: _value(v) for k, v in variables.genset_kw.items()},
        genset_on={k: _value(v) > 0.5 for k, v in variables.genset_on.items()},
        pv_kw={k: _value(v) for k, v in variables.pv_kw.items()},
        grid_import_kw={k: _value(v) for k, v in variables.grid_kw.items()},
        edge_flow_kw={k: _value(v) for k, v in variables.flow_kw.items()},
        spill_kw={k: _value(v) for k, v in variables.spill_kw.items()},
        warm_start={v.name: _value(v) for v in model.variables()} if collect_warm_start else {},
        search_seconds=solver.search_seconds,
    )


def _objective_value(model: pulp.LpProblem) -> float:
    value = pulp.value(model.objective)
    return 0.0 if value is None else float(value)
