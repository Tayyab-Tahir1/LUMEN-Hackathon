"""Degraded-mode controller: when SCADA/telemetry is lost for a cell, the operator can no longer
send it fresh breaker or dispatch commands, so it must hold the last command that actually reached
it -- not default to fully-on, fully-off, or any newly computed value -- until telemetry returns.
Cells with working telemetry still get the live controller's decision every tick.

S3 retrofits this onto the widened `Controller` protocol (`decide(state, forecast) -> Actions`, see
docs/ENGINE.md), so it now wraps *any* controller -- a baseline or the MILP -- rather than exposing
its own bespoke decision type. It is the one controller that is deliberately stateful: holding a
command across ticks is the entire point, so it remembers the last `Actions` it issued.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lumen_sim.engine.baselines import Controller
from lumen_sim.engine.state import Actions, DerState, ForecastWindow, SimState

STALE_ALERT = "scada_stale"


def _asset_cells(der: DerState) -> dict[str, str]:
    cells = {asset.id: asset.cell_id for asset in der.ev_clusters}
    cells.update({asset.id: asset.cell_id for asset in der.batteries})
    cells.update({asset.id: asset.cell_id for asset in der.gensets})
    return cells


@dataclass
class DegradedController:
    """Wraps `inner`, freezing every command aimed at a cell in `scada_lost_cell_ids`.

    `asset_cell_ids` supplements the asset -> cell mapping read from `SimState.der`, for assets a
    scenario dispatches but does not surface in the DER runtime snapshot.
    """

    inner: Controller
    scada_lost_cell_ids: frozenset[str] = frozenset()
    asset_cell_ids: dict[str, str] = field(default_factory=dict)
    _last: Actions | None = field(default=None, init=False, repr=False)

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        fresh = self.inner.decide(state, forecast)
        alerts = fresh.alerts + tuple(
            (STALE_ALERT, cell_id) for cell_id in sorted(self.scada_lost_cell_ids)
        )
        held = self._last
        if held is None or not self.scada_lost_cell_ids:
            self._last = fresh
            return _with_alerts(fresh, alerts)

        stale = self.scada_lost_cell_ids
        cell_of = _asset_cells(state.der) | self.asset_cell_ids
        merged = Actions(
            forced_off_cells=(fresh.forced_off_cells - stale) | (held.forced_off_cells & stale),
            der_setpoints_kw=_merge_by_cell(fresh.der_setpoints_kw, held.der_setpoints_kw, cell_of, stale),
            genset_on=_merge_by_cell(fresh.genset_on, held.genset_on, cell_of, stale),
            genset_level_kw=_merge_by_cell(
                fresh.genset_level_kw, held.genset_level_kw, cell_of, stale
            ),
            pv_curtailment_kw=_merge_by_cell(
                fresh.pv_curtailment_kw, held.pv_curtailment_kw, cell_of, stale
            ),
            alerts=alerts,
            tier_exempt=fresh.tier_exempt,
            islanding_mode=fresh.islanding_mode,
            planned_vs_applied=dict(fresh.planned_vs_applied),
        )
        self._last = merged
        return merged


def _with_alerts(actions: Actions, alerts: tuple[tuple[str, str], ...]) -> Actions:
    return Actions(
        forced_off_cells=actions.forced_off_cells,
        der_setpoints_kw=dict(actions.der_setpoints_kw),
        genset_on=dict(actions.genset_on),
        genset_level_kw=dict(actions.genset_level_kw),
        pv_curtailment_kw=dict(actions.pv_curtailment_kw),
        alerts=alerts,
        tier_exempt=actions.tier_exempt,
        islanding_mode=actions.islanding_mode,
        planned_vs_applied=dict(actions.planned_vs_applied),
    )


def _merge_by_cell(
    fresh: dict, held: dict, cell_of: dict[str, str], stale_cells: frozenset[str]
) -> dict:
    """Fresh commands for healthy cells' assets, held commands for stale cells' assets.

    An asset whose cell is unknown is treated as healthy: the model should not silently freeze a
    command because a mapping is missing.
    """
    merged = {
        asset_id: value
        for asset_id, value in fresh.items()
        if cell_of.get(asset_id) not in stale_cells
    }
    merged.update(
        {
            asset_id: value
            for asset_id, value in held.items()
            if cell_of.get(asset_id) in stale_cells
        }
    )
    return merged
