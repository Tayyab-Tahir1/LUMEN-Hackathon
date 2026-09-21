"""The safety gate: the last thing between a controller's intent and a real asset (docs/LIVE.md §6).

Everything a controller emits passes through `SafetyGate.screen` before any sink sees it. The gate
is deliberately dumb and deliberately unavoidable -- it re-derives its limits from *this tick's
telemetry*, not from what the controller believed, so a stale or over-confident optimiser cannot
talk its way past it.

In order:

1. **Switching is demoted, always.** `Actions.forced_off_cells` becomes an advisory work order in
   every mode (`port.advisory_for_switching`). There is no branch in which it does not.
2. **Watchdog.** No telemetry fresher than `watchdog_s` and every DER command is refused; past
   `release_after_s` the gate stops asking the plant to hold and tells it to release to local
   control, which is what a transfer switch or a charger's own fallback profile is for.
3. **Mode.** `shadow` sends nothing at all and records what it would have done. `advisory` turns
   DER setpoints into proposals for the operator queue. `closed_loop_der` is the only mode in
   which a setpoint can reach an asset, and only for an allow-listed asset id.
4. **Per-asset bounds.** Rating and rate-of-change are *clamped* (a smaller safe setpoint beats
   reverting to an unknown one, and the charger would clamp anyway); the allow-list and the
   reserve-SoC floor *reject* (those mean "do not command this asset at all").

Every decision -- approved, clamped, rejected -- comes back as a `CommandResult` for the audit log.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from lumen_sim.engine.state import Actions, DerState
from lumen_sim.plant.port import (
    REASON_ADVISORY_MODE,
    REASON_NOT_ALLOW_LISTED,
    REASON_NOT_COMMANDABLE,
    REASON_RESERVE_FLOOR,
    REASON_SHADOW_MODE,
    REASON_WATCHDOG,
    CommandClass,
    CommandResult,
    PlantCommand,
    PlantSnapshot,
    advisory_for_switching,
)

logger = logging.getLogger(__name__)

__all__ = ["AssetLimits", "GateDecision", "LiveMode", "SafetyGate", "Watchdog"]


class LiveMode(StrEnum):
    """The pilot ladder. A session may only ever move one rung at a time, by an operator."""

    shadow = "shadow"
    advisory = "advisory"
    closed_loop_der = "closed_loop_der"


#: Fraction of an asset's rating a single tick may move its setpoint by.
RATE_LIMIT_FRACTION = 0.5
#: Below this kW a clamp is not worth recording.
_CLAMP_EPSILON_KW = 1e-6


@dataclass(frozen=True)
class Watchdog:
    """No fresh telemetry -> stop commanding; still no telemetry -> stop asking to hold."""

    stale_after_s: float = 1800.0  # two production ticks
    release_after_s: float = 5400.0  # six production ticks

    def verdict(self, age_s: float | None) -> tuple[bool, str | None]:
        """(tripped, directive). `age_s is None` means nothing has ever arrived."""
        if age_s is None:
            return True, "release_to_local_control"
        if age_s > self.release_after_s:
            return True, "release_to_local_control"
        if age_s > self.stale_after_s:
            return True, "hold_last_safe"
        return False, None


@dataclass(frozen=True)
class AssetLimits:
    """This tick's real envelope for one asset, derived from telemetry, not from the plan."""

    asset_id: str
    min_kw: float  # most negative (discharge) setpoint allowed
    max_kw: float  # most positive (charge) setpoint allowed
    max_delta_kw: float
    soc: float | None = None
    reserve_soc: float | None = None

    def clamp(self, requested_kw: float, previous_kw: float) -> tuple[float, list[str]]:
        notes: list[str] = []
        bounded = max(self.min_kw, min(self.max_kw, requested_kw))
        if abs(bounded - requested_kw) > _CLAMP_EPSILON_KW:
            notes.append(f"clamped to rating [{self.min_kw:.1f}, {self.max_kw:.1f}] kW")
        limited = max(
            previous_kw - self.max_delta_kw, min(previous_kw + self.max_delta_kw, bounded)
        )
        if abs(limited - bounded) > _CLAMP_EPSILON_KW:
            notes.append(f"rate-limited to {self.max_delta_kw:.1f} kW/tick from {previous_kw:.1f} kW")
        return limited, notes

    @property
    def below_reserve(self) -> bool:
        return (
            self.soc is not None and self.reserve_soc is not None and self.soc <= self.reserve_soc
        )


def limits_from(der: DerState, *, rate_limit_fraction: float = RATE_LIMIT_FRACTION) -> dict[str, AssetLimits]:
    """Per-asset envelopes from the estimated DER runtime.

    An EV cluster's discharge limit is `available_kw_discharge`, which already carries this hour's
    plug-in availability and the cold derate, and its `available_kwh` already sits above the
    reserve floor -- so the gate inherits the engine's own physics rather than reinventing them.
    """
    limits: dict[str, AssetLimits] = {}
    for cluster in der.ev_clusters:
        rating = max(cluster.available_kw_charge, cluster.available_kw_discharge)
        limits[cluster.id] = AssetLimits(
            asset_id=cluster.id,
            min_kw=-cluster.available_kw_discharge,
            max_kw=cluster.available_kw_charge,
            max_delta_kw=max(rating * rate_limit_fraction, 1.0),
            soc=cluster.soc_mean,
            reserve_soc=cluster.reserve_soc,
        )
    for battery in der.batteries:
        rating = max(battery.p_charge_kw, battery.p_discharge_kw)
        limits[battery.id] = AssetLimits(
            asset_id=battery.id,
            min_kw=-battery.p_discharge_kw,
            max_kw=battery.p_charge_kw,
            max_delta_kw=max(rating * rate_limit_fraction, 1.0),
            soc=battery.soc,
            reserve_soc=0.0,
        )
    for genset in der.gensets:
        limits[genset.id] = AssetLimits(
            asset_id=genset.id, min_kw=0.0, max_kw=genset.kw,
            max_delta_kw=max(genset.kw * rate_limit_fraction, 1.0),
        )
    return limits


@dataclass(frozen=True)
class GateDecision:
    """What leaves the gate. `commands` go to the plant; `results` are already final."""

    commands: tuple[PlantCommand, ...] = ()
    results: tuple[CommandResult, ...] = ()
    approved: Actions = field(default_factory=Actions)
    watchdog_tripped: bool = False
    directive: str | None = None

    @property
    def rejected(self) -> tuple[CommandResult, ...]:
        return tuple(r for r in self.results if r.status == "rejected")


@dataclass
class SafetyGate:
    """Screens one tick's `Actions`. Stateful only in remembering last tick's setpoints."""

    mode: LiveMode = LiveMode.advisory
    allow_list: frozenset[str] = frozenset()
    #: Assets the plant has a real command path to. Empty means "do not check" (the simulator);
    #: a live gateway passes its OCPP-reachable EV cluster ids, so a battery or genset setpoint is
    #: refused here, with a reason, instead of being handed to a sink that cannot deliver it.
    commandable_asset_ids: frozenset[str] = frozenset()
    watchdog: Watchdog = field(default_factory=Watchdog)
    rate_limit_fraction: float = RATE_LIMIT_FRACTION
    _previous_kw: dict[str, float] = field(default_factory=dict, repr=False)

    def screen(self, actions: Actions, snapshot: PlantSnapshot, *, now: datetime) -> GateDecision:
        commands: list[PlantCommand] = []
        results: list[CommandResult] = []

        advisories = advisory_for_switching(actions, now=now, prefix=f"t{snapshot.state.tick}")
        tripped, directive = self.watchdog.verdict(snapshot.telemetry_age_s(now))
        limits = limits_from(snapshot.state.der, rate_limit_fraction=self.rate_limit_fraction)

        if self.mode is LiveMode.shadow:
            results.extend(_shadow_results(advisories, actions, now))
            return GateDecision(results=tuple(results), watchdog_tripped=tripped, directive=directive)

        commands.extend(advisories)
        approved_setpoints: dict[str, float] = {}
        approved_genset_on: dict[str, bool] = {}
        approved_genset_level: dict[str, float] = {}

        for asset_id, requested_kw in sorted(actions.der_setpoints_kw.items()):
            command, result = self._screen_setpoint(
                asset_id, requested_kw, limits.get(asset_id), tripped, now, snapshot.state.tick
            )
            if result is not None:
                results.append(result)
            if command is None:
                continue
            commands.append(command)
            if self.mode is LiveMode.closed_loop_der:
                approved_setpoints[asset_id] = float(command.payload["setpoint_kw"])  # type: ignore[arg-type]
                self._previous_kw[asset_id] = approved_setpoints[asset_id]

        for asset_id, on in sorted(actions.genset_on.items()):
            command, result = self._screen_genset(
                asset_id, on, actions.genset_level_kw.get(asset_id), limits.get(asset_id),
                tripped, now, snapshot.state.tick,
            )
            if result is not None:
                results.append(result)
            if command is None:
                continue
            commands.append(command)
            if self.mode is LiveMode.closed_loop_der:
                approved_genset_on[asset_id] = on
                approved_genset_level[asset_id] = float(
                    command.payload.get("level_kw") or actions.genset_level_kw.get(asset_id, 0.0)
                )

        approved = Actions(
            der_setpoints_kw=approved_setpoints,
            genset_on=approved_genset_on,
            genset_level_kw={
                a: kw for a, kw in approved_genset_level.items()
                if a in approved_genset_on and actions.genset_level_kw.get(a) is not None
            },
            alerts=actions.alerts,
            islanding_mode=actions.islanding_mode,
        )
        return GateDecision(
            commands=tuple(commands), results=tuple(results), approved=approved,
            watchdog_tripped=tripped, directive=directive,
        )

    # --- per-command screening -------------------------------------------------------------------

    def _screen_setpoint(
        self, asset_id: str, requested_kw: float, limits: AssetLimits | None,
        tripped: bool, now: datetime, tick: int,
    ) -> tuple[PlantCommand | None, CommandResult | None]:
        command_id = f"t{tick}-der-{asset_id}"
        if self.mode is LiveMode.advisory:
            return (
                _advisory_proposal(command_id, asset_id, requested_kw, now),
                None,  # the sink reports it; nothing is decided here
            )
        if tripped:
            return None, _reject(command_id, asset_id, REASON_WATCHDOG, now)
        if asset_id not in self.allow_list:
            return None, _reject(command_id, asset_id, REASON_NOT_ALLOW_LISTED, now)
        if self.commandable_asset_ids and asset_id not in self.commandable_asset_ids:
            return None, _reject(command_id, asset_id, REASON_NOT_COMMANDABLE, now)
        if limits is None:
            return None, _reject(command_id, asset_id, "asset is not in this plant's DER state", now)
        if requested_kw < 0 and limits.below_reserve:
            return None, _reject(command_id, asset_id, REASON_RESERVE_FLOOR, now)
        applied_kw, notes = limits.clamp(requested_kw, self._previous_kw.get(asset_id, 0.0))
        return (
            PlantCommand(
                command_id=command_id,
                command_class=CommandClass.der_setpoint,
                asset_id=asset_id,
                payload={
                    "setpoint_kw": applied_kw,
                    "requested_kw": requested_kw,
                    "clamps": notes,
                },
                issued_at=now,
            ),
            None,
        )

    def _screen_genset(
        self, asset_id: str, on: bool, level_kw: float | None, limits: AssetLimits | None,
        tripped: bool, now: datetime, tick: int,
    ) -> tuple[PlantCommand | None, CommandResult | None]:
        command_id = f"t{tick}-genset-{asset_id}"
        payload = {"kind": "genset_dispatch", "on": on, "level_kw": level_kw}
        if self.mode is LiveMode.advisory:
            return (
                PlantCommand(command_id, CommandClass.advisory, asset_id, payload, now),
                None,
            )
        if tripped:
            return None, _reject(command_id, asset_id, REASON_WATCHDOG, now)
        if asset_id not in self.allow_list:
            return None, _reject(command_id, asset_id, REASON_NOT_ALLOW_LISTED, now)
        if self.commandable_asset_ids and asset_id not in self.commandable_asset_ids:
            return None, _reject(command_id, asset_id, REASON_NOT_COMMANDABLE, now)
        if limits is not None and level_kw is not None:
            # A genset's dispatch level gets the same rating and rate-of-change treatment a
            # storage setpoint does; only the sign convention differs (a genset never imports).
            applied, notes = limits.clamp(max(0.0, level_kw), self._previous_kw.get(asset_id, 0.0))
            payload = {**payload, "level_kw": applied, "requested_level_kw": level_kw, "clamps": notes}
            self._previous_kw[asset_id] = applied
        return PlantCommand(command_id, CommandClass.der_setpoint, asset_id, payload, now), None


def _advisory_proposal(command_id: str, asset_id: str, kw: float, now: datetime) -> PlantCommand:
    verb = "discharge" if kw < 0 else "charge"
    return PlantCommand(
        command_id=command_id,
        command_class=CommandClass.advisory,
        asset_id=asset_id,
        payload={
            "kind": "der_setpoint_proposal",
            "setpoint_kw": kw,
            "text": f"Lumen proposes {asset_id} {verb} at {abs(kw):.1f} kW.",
            "reason": REASON_ADVISORY_MODE,
        },
        issued_at=now,
    )


def _shadow_results(
    advisories: tuple[PlantCommand, ...], actions: Actions, now: datetime
) -> list[CommandResult]:
    """What Lumen would have done, recorded and not sent."""
    rows = [
        CommandResult(
            command_id=command.command_id, command_class=command.command_class,
            asset_id=command.asset_id, status="advisory_only", reason=REASON_SHADOW_MODE,
            sink=None, at=now, payload=dict(command.payload),
        )
        for command in advisories
    ]
    rows.extend(
        CommandResult(
            command_id=f"shadow-der-{asset_id}", command_class=CommandClass.der_setpoint,
            asset_id=asset_id, status="advisory_only", reason=REASON_SHADOW_MODE, sink=None,
            at=now, payload={"would_have_set_kw": kw},
        )
        for asset_id, kw in sorted(actions.der_setpoints_kw.items())
    )
    rows.extend(
        CommandResult(
            command_id=f"shadow-genset-{asset_id}", command_class=CommandClass.der_setpoint,
            asset_id=asset_id, status="advisory_only", reason=REASON_SHADOW_MODE, sink=None,
            at=now, payload={"would_have_run": on},
        )
        for asset_id, on in sorted(actions.genset_on.items())
    )
    return rows


def _reject(command_id: str, asset_id: str, reason: str, now: datetime) -> CommandResult:
    return CommandResult(
        command_id=command_id, command_class=CommandClass.der_setpoint, asset_id=asset_id,
        status="rejected", reason=reason, sink=None, at=now,
    )
