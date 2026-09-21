"""State estimator: partial telemetry + the city twin -> one complete `SimState` (docs/LIVE.md §1).

A controller must never have to ask "is this field real". `estimate()` therefore always returns a
complete `SimState`, and says separately, per point, how each part of it was obtained:

- a mapped point that arrived fresh is used as-is (`Quality.good`);
- a mapped point past its `max_age_s` is `Quality.stale`, and its cell id is handed to the
  `DegradedController` so commands to that cell freeze at their last good value -- the behaviour
  `engine/degraded.py` already implements for exactly this case;
- a mapped point that never arrived is `Quality.missing`;
- a fresh point whose *source* flags it bad is `Quality.substituted`.

What fills a gap is the point's `substitute` policy: `model` (the twin's synthetic value for that
cell/tier/hour -- the default, and the reason a city can start with three metering points mapped),
`last_good` (hold the last reading; right for slow-moving fuel and SoC), or `fail` (stop, naming
the tag).

Pack energy and genset fuel are *tracked*, not just read: telemetry overwrites them when it is
good, and the runner integrates this tick's dispatch into them (`plant/runner.py`) exactly as the
batch `Stepper` does, so an unmetered asset still evolves sensibly instead of freezing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import Tier
from lumen_sim.engine.der_dynamics import battery_runtime, ev_cluster_runtime, genset_runtime
from lumen_sim.engine.islands import compute_islands
from lumen_sim.engine.state import DerState, ForecastWindow, SimState
from lumen_sim.plant.point_map import PointMap, PointMapError, PointSpec, TargetKind, convert_to_si
from lumen_sim.plant.port import PlantSnapshot, PointQuality, Quality
from lumen_sim.plant.telemetry import BufferedValue
from lumen_sim.plant.twin import TwinPrior

logger = logging.getLogger(__name__)

__all__ = ["EstimationFailed", "Resolved", "StateEstimator"]

#: Essential share assumed for a measured tier total when the twin's own prior for it is zero.
#: Non-sheddable tiers are treated as fully essential -- the conservative reading for a tool whose
#: headline number is survival hours.
_FALLBACK_ESSENTIAL_SHARE = 0.5


class EstimationFailed(RuntimeError):
    """A point with `substitute: fail` is not usable. Names the tag and why."""


@dataclass(frozen=True)
class Resolved:
    """One point map row, resolved for this tick."""

    spec: PointSpec
    value: float | bool | str | None
    quality: Quality
    source: str  # "telemetry" | "last_good" | "model"
    ts: datetime | None
    age_s: float | None

    @property
    def usable(self) -> bool:
        return self.value is not None and self.source == "telemetry"


@dataclass
class StateEstimator:
    """Assembles `PlantSnapshot`s. Stateful on purpose: it carries last-good values and the DER
    energy/fuel it is tracking between ticks."""

    point_map: PointMap
    twin: TwinPrior
    activated_shelter_ids: frozenset[str] = frozenset()
    energy_kwh: dict[str, float] = field(default_factory=dict)
    fuel_kwh: dict[str, float] = field(default_factory=dict)
    genset_on: dict[str, bool] = field(default_factory=dict)
    _last_good: dict[str, tuple[object, datetime]] = field(default_factory=dict, repr=False)
    _cell_of_asset: dict[str, str] = field(default_factory=dict, repr=False)
    _capacity_kwh: dict[str, float] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not self.energy_kwh:
            self.energy_kwh = self.twin.initial_energy_kwh()
        if not self.fuel_kwh:
            self.fuel_kwh = self.twin.initial_fuel_kwh()
        # Static for the session's lifetime; recomputing them per point per tick is the one place
        # this loop would get quadratic in (points x assets).
        self._cell_of_asset = self.twin.cell_of_asset()
        self._capacity_kwh = self.twin.capacity_kwh()

    @property
    def known_tags(self) -> frozenset[str]:
        return frozenset(p.tag for p in self.point_map.points)

    # --- the one public call -------------------------------------------------------------------

    def estimate(
        self, *, tick: int, now: datetime, values: dict[str, BufferedValue]
    ) -> PlantSnapshot:
        resolved = [self._resolve(spec, now, values) for spec in self.point_map.points]
        by_kind: dict[TargetKind, list[Resolved]] = {}
        for row in resolved:
            by_kind.setdefault(row.spec.parsed.kind, []).append(row)

        temp_c = self._scalar(by_kind, TargetKind.weather_temp_c, self.twin.temperature_c(tick))
        import_cap = self._scalar(
            by_kind, TargetKind.grid_import_cap_kw, self.twin.grid_import_cap_kw
        )
        demand = self._demand(tick, by_kind.get(TargetKind.cell_tier_demand_kw, ()))
        energised = self._energised(tick, by_kind.get(TargetKind.cell_energised, ()))
        damaged = self._damaged_edges(by_kind.get(TargetKind.feeder_status, ()))
        self._absorb_der_telemetry(by_kind)

        state = SimState(
            tick=tick,
            energised_cells=energised,
            damaged_edges=damaged,
            islands=compute_islands(self.twin.all_cell_ids, self.twin.city.edges, energised, damaged),
            demand_by_cell=demand,
            der=self._der_state(tick, temp_c),
            grid_import_cap_kw=import_cap,
            weather_now_c=temp_c,
        )
        quality = tuple(self._quality_row(row) for row in resolved)
        newest = max((row.ts for row in resolved if row.ts is not None), default=None)
        return PlantSnapshot(
            state=state,
            taken_at=now,
            quality=quality,
            degraded_cell_ids=frozenset(
                q.cell_id for q in quality if q.is_degrading and q.cell_id is not None
            ),
            newest_telemetry_at=newest,
        )

    def forecast(self, tick: int, horizon_ticks: int) -> ForecastWindow:
        """Lookahead from the twin: the load model, the weather series and a held import cap.

        A real plant's own forecast (a DSO day-ahead profile, a TSO capacity schedule) would be
        mapped in the same way demand is; until a city has one to map, the twin's is what there
        is, and it is the same one the batch path uses. See docs/LIVE.md §8.
        """
        ticks = tuple(tick + 1 + i for i in range(max(0, horizon_ticks)))
        return ForecastWindow(
            ticks=ticks,
            demand_by_cell=tuple(self.twin.demand_by_cell(t, self.activated_shelter_ids) for t in ticks),
            temperature_c=tuple(self.twin.temperature_c(t) for t in ticks),
            grid_import_cap_kw=tuple(self.twin.grid_import_cap_kw for _ in ticks),
        )

    # --- resolution ----------------------------------------------------------------------------

    def _resolve(
        self, spec: PointSpec, now: datetime, values: dict[str, BufferedValue]
    ) -> Resolved:
        buffered = values.get(spec.tag)
        if buffered is None:
            return self._substitute(spec, Quality.missing, None, None, "no reading has ever arrived")
        age_s = buffered.age_s(now)
        if buffered.point.source_says_bad:
            return self._substitute(
                spec, Quality.substituted, buffered.point.ts, age_s,
                f"source flagged the reading {buffered.point.quality!r}",
            )
        if age_s > spec.max_age_s:
            return self._substitute(
                spec, Quality.stale, buffered.point.ts, age_s,
                f"{age_s:.0f}s old, limit is {spec.max_age_s:.0f}s",
            )
        try:
            value = convert_to_si(buffered.point.value, spec)
        except PointMapError as exc:
            # A single unparseable reading must not end a live session: treat it exactly like a
            # source-flagged bad value -- substitute, mark the cell degraded, keep going.
            logger.warning("tag %s: %s", spec.tag, exc)
            return self._substitute(
                spec, Quality.substituted, buffered.point.ts, age_s, f"unusable value: {exc}"
            )
        self._last_good[spec.target] = (value, buffered.point.ts)
        return Resolved(spec, value, Quality.good, "telemetry", buffered.point.ts, age_s)

    def _substitute(
        self, spec: PointSpec, quality: Quality, ts: datetime | None, age_s: float | None, why: str
    ) -> Resolved:
        if spec.substitute == "fail":
            raise EstimationFailed(
                f"tag {spec.tag!r} -> {spec.target!r} is unusable ({why}) and its substitute "
                "policy is `fail`; fix the feed or change the policy to `model`/`last_good`"
            )
        if spec.substitute == "last_good":
            held = self._last_good.get(spec.target)
            if held is not None:
                return Resolved(spec, held[0], quality, "last_good", ts or held[1], age_s)
        return Resolved(spec, None, quality, "model", ts, age_s)

    def _quality_row(self, row: Resolved) -> PointQuality:
        return PointQuality(
            target=row.spec.target,
            quality=row.quality,
            tag=row.spec.tag,
            source=row.source,
            ts=row.ts,
            age_s=row.age_s,
            cell_id=self._cell_of(row.spec),
        )

    def _cell_of(self, spec: PointSpec) -> str | None:
        parsed = spec.parsed
        if parsed.kind in (TargetKind.cell_energised, TargetKind.cell_tier_demand_kw):
            return parsed.entity_id
        if parsed.kind is TargetKind.feeder_status:
            return parsed.feeder_a  # a tie degrades the cell on Lumen's side of it
        if parsed.entity_id is not None:
            return self._cell_of_asset.get(parsed.entity_id)
        return None

    # --- field assembly ------------------------------------------------------------------------

    @staticmethod
    def _usable(rows) -> list[Resolved]:
        return [row for row in rows if row.value is not None]

    def _scalar(self, by_kind, kind: TargetKind, fallback: float | None) -> float | None:
        rows = self._usable(by_kind.get(kind, ()))
        return float(rows[0].value) if rows else fallback  # type: ignore[arg-type]

    def _demand(self, tick: int, rows) -> dict[str, dict[Tier, TierDemand]]:
        prior = self.twin.demand_by_cell(tick, self.activated_shelter_ids)
        usable = self._usable(rows)
        if not usable:
            return prior
        measured = dict(prior)
        for row in usable:
            parsed = row.spec.parsed
            cell_id, tier = parsed.entity_id, parsed.tier
            if cell_id not in measured or tier is None:
                continue
            tiers = dict(measured[cell_id])
            tiers[tier] = _split_like(float(row.value), tiers.get(tier), tier)  # type: ignore[arg-type]
            measured[cell_id] = tiers
        return measured

    def _energised(self, tick: int, rows) -> frozenset[str]:
        energised = set(self.twin.energised_cells(tick))
        for row in self._usable(rows):
            cell_id = row.spec.parsed.entity_id
            if cell_id is None:
                continue
            if row.value:
                energised.add(cell_id)
            else:
                energised.discard(cell_id)
        return frozenset(energised)

    def _damaged_edges(self, rows) -> frozenset[frozenset[str]]:
        damaged = set(self.twin.stepper.damaged_edges)
        for row in self._usable(rows):
            key = row.spec.parsed.edge_key
            if key is None:
                raise PointMapError(
                    f"tag {row.spec.tag!r}: feeder pair was never resolved; "
                    "call PointMap.validate_against_city before estimating"
                )
            if row.value:
                damaged.discard(key)
            else:
                damaged.add(key)
        return frozenset(damaged)

    def _absorb_der_telemetry(self, by_kind) -> None:
        capacity = self._capacity_kwh
        for kind in (TargetKind.ev_cluster_soc, TargetKind.battery_soc):
            for row in self._usable(by_kind.get(kind, ())):
                asset_id = row.spec.parsed.entity_id
                if asset_id in capacity:
                    self.energy_kwh[asset_id] = float(row.value) * capacity[asset_id]  # type: ignore[arg-type]
        for row in self._usable(by_kind.get(TargetKind.genset_fuel_kwh, ())):
            asset_id = row.spec.parsed.entity_id
            if asset_id in self.fuel_kwh:
                self.fuel_kwh[asset_id] = max(0.0, float(row.value))  # type: ignore[arg-type]

    def _der_state(self, tick: int, temp_c: float) -> DerState:
        hour = self.twin.tick_time(tick).hour
        fleet = self.twin.ctx.fleet
        return DerState(
            ev_clusters=tuple(
                ev_cluster_runtime(c, hour, temp_c, self.energy_kwh.get(c.id))
                for c in fleet.ev_clusters
            ),
            gensets=tuple(
                genset_runtime(g, self.fuel_kwh.get(g.id, 0.0), self.genset_on.get(g.id, False))
                for g in fleet.gensets
            ),
            batteries=tuple(
                battery_runtime(b, self.energy_kwh.get(b.id)) for b in fleet.batteries
            ),
        )


def _split_like(total_kw: float, prior: TierDemand | None, tier: Tier) -> TierDemand:
    """Splits a measured tier total into essential/comfort using the twin's own ratio for it.

    Telemetry gives one number per tier; the engine needs the essential/comfort split that the
    synthetic model derives from each site's kind. Reusing the prior's ratio keeps a measured cell
    comparable with a modelled one. With no prior to copy (a tier the twin expects zero of),
    a non-sheddable tier is taken as fully essential.
    """
    total_kw = max(0.0, total_kw)
    if prior is not None and prior.total_kw > 0:
        share = prior.essential_kw / prior.total_kw
    else:
        share = 1.0 if not tier.sheddable else _FALLBACK_ESSENTIAL_SHARE
    essential = total_kw * share
    return TierDemand(essential, total_kw - essential)
