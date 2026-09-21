"""`PlantPort`: the state-in / commands-out protocol a controller runs against (docs/LIVE.md §1).

A controller is already portable -- `decide(SimState, ForecastWindow) -> Actions` knows nothing
about where the state came from. This module is the other half of that seam: what a *plant* (the
simulator, a recorded export, or a live control room) must offer so that the identical controller,
risk engine and `TickRecord` stream work against it.

Three command classes exist, and the third one exists so that the refusal is explicit rather than
merely absent:

- `advisory` -- a work order or operator message. The only class enabled by default, and the only
  class a read-only plant can ever accept.
- `der_setpoint` -- an OCPP `SetChargingProfile`, a battery setpoint, a genset dispatch. Behind an
  explicit mode *and* an asset allow-list (`plant/safety.py`).
- `switching` -- breakers. **Never implemented.** `PlantCapabilities` refuses to be constructed
  with it (`switching_is_refused_by_construction`), and `Actions.forced_off_cells` -- the only
  field that means "open a breaker" -- is translated into an advisory work order by every plant on
  every path in every mode. Lumen never operates a breaker (docs/PILOT.md §1).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol, runtime_checkable

from lumen_sim.engine.state import Actions, ForecastWindow, SimState


class Quality(StrEnum):
    """Per-field provenance of an estimated `SimState` (IEC 61850-flavoured, deliberately small).

    `good` -- a mapped point that arrived fresher than its `max_age_s`, flagged good by its source.
    `stale` -- a mapped point that has arrived before but has now stopped updating.
    `missing` -- a mapped point that has never arrived.
    `substituted` -- a mapped point that arrived fresh but whose *source* flags it bad (an OPC UA
    StatusCode, an IEC 61850 quality bit), so the estimator used the twin or the last good value.

    All three of the non-`good` qualities put their cell into degraded mode: in each case Lumen is
    not seeing that part of the grid properly, which is precisely the condition
    `engine/degraded.py` exists for -- hold the last command that actually reached the cell.
    """

    good = "good"
    stale = "stale"
    missing = "missing"
    substituted = "substituted"


DEGRADING_QUALITIES: frozenset[Quality] = frozenset(
    {Quality.stale, Quality.missing, Quality.substituted}
)


class CommandClass(StrEnum):
    advisory = "advisory"
    der_setpoint = "der_setpoint"
    switching = "switching"


#: The classes a `PlantCapabilities` may declare. `switching` is deliberately absent.
COMMANDABLE_CLASSES: frozenset[CommandClass] = frozenset(
    {CommandClass.advisory, CommandClass.der_setpoint}
)

CommandStatus = Literal["sent", "acknowledged", "rejected", "advisory_only"]

#: Why a command was refused. Stable strings -- the console and the audit log key off them.
REASON_SWITCHING_REFUSED = "switching_refused_by_construction"
REASON_NOT_CAPABLE = "plant_does_not_accept_this_command_class"
REASON_NOT_ALLOW_LISTED = "asset_not_in_allow_list"
REASON_NOT_COMMANDABLE = "plant_has_no_command_path_to_this_asset"
REASON_SHADOW_MODE = "shadow_mode_nothing_sent"
REASON_ADVISORY_MODE = "advisory_mode_operator_approval_required"
REASON_RATE_LIMIT = "rate_of_change_limit"
REASON_RATING = "outside_asset_rating"
REASON_RESERVE_FLOOR = "below_reserve_soc_floor"
REASON_WATCHDOG = "watchdog_no_fresh_telemetry"


class SwitchingRefused(RuntimeError):
    """Raised if anything ever tries to route a `switching` command to a plant."""


@dataclass(frozen=True)
class PointQuality:
    """One model field's provenance this tick. `tag` is `None` for a field no point maps to."""

    target: str
    quality: Quality
    tag: str | None = None
    source: str | None = None  # "telemetry" | "last_good" | "model"
    ts: datetime | None = None  # timestamp carried by the reading itself
    age_s: float | None = None
    cell_id: str | None = None  # which cell this field belongs to, for degraded-mode grouping

    @property
    def is_degrading(self) -> bool:
        return self.quality in DEGRADING_QUALITIES


@dataclass(frozen=True)
class PlantSnapshot:
    """One read of the plant: a complete `SimState` plus how much of it was actually measured.

    `state` is always complete -- the estimator fills every gap from the twin -- so a controller
    never has to reason about missing fields. `quality` is how it was filled, and
    `degraded_cell_ids` is the subset a `DegradedController` must freeze commands for.
    """

    state: SimState
    taken_at: datetime
    quality: tuple[PointQuality, ...] = ()
    degraded_cell_ids: frozenset[str] = frozenset()
    #: Freshest telemetry timestamp in this snapshot; `None` when nothing has ever arrived.
    newest_telemetry_at: datetime | None = None

    def quality_counts(self) -> dict[str, int]:
        counts = {q.value: 0 for q in Quality}
        for row in self.quality:
            counts[row.quality.value] += 1
        return counts

    def telemetry_age_s(self, now: datetime) -> float | None:
        if self.newest_telemetry_at is None:
            return None
        return max(0.0, (now - self.newest_telemetry_at).total_seconds())


@dataclass(frozen=True)
class PlantCommand:
    """One thing Lumen wants the plant to do. Built by the safety gate, consumed by a sink."""

    command_id: str
    command_class: CommandClass
    asset_id: str  # an asset id, a cell id for an advisory, or "" for a plant-wide message
    payload: dict[str, object] = field(default_factory=dict)
    issued_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.command_class is CommandClass.switching:
            raise SwitchingRefused(
                f"{REASON_SWITCHING_REFUSED}: refusing to build a switching command for "
                f"{self.asset_id!r}; breaker operations are not in Lumen's command set"
            )


@dataclass(frozen=True)
class CommandResult:
    """What became of one command. `advisory_only` means it reached an operator, not an asset."""

    command_id: str
    command_class: CommandClass
    asset_id: str
    status: CommandStatus
    reason: str | None = None
    sink: str | None = None
    at: datetime | None = None
    payload: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ApplyReport:
    """The outcome of one `apply` call.

    `accepted` is what the plant will actually act on -- in `shadow` and `advisory` modes that is
    an empty `Actions`, which is the whole point of those modes.
    """

    results: tuple[CommandResult, ...] = ()
    accepted: Actions = field(default_factory=Actions)

    def by_status(self, status: CommandStatus) -> tuple[CommandResult, ...]:
        return tuple(r for r in self.results if r.status == status)

    @property
    def rejected(self) -> tuple[CommandResult, ...]:
        return self.by_status("rejected")


@dataclass(frozen=True)
class PlantCapabilities:
    """What a plant will accept. Constructing one that accepts `switching` raises."""

    plant_id: str
    description: str
    accepts: frozenset[CommandClass] = frozenset({CommandClass.advisory})
    #: DER asset ids this plant has a real command path to, before the mode/allow-list gate.
    #: A live gateway's OCPP sink reaches EV clusters and nothing else, so a battery or genset id
    #: is refused here -- with a reason -- rather than being sent somewhere that cannot take it.
    commandable_asset_ids: frozenset[str] = frozenset()
    #: Seconds of wall clock per tick this plant expects (900 = the 15-minute production tick).
    tick_seconds: float = 900.0
    #: True when the plant can only be read (a recording, a read-only feed).
    read_only: bool = False

    def __post_init__(self) -> None:
        if CommandClass.switching in self.accepts:
            raise SwitchingRefused(
                f"{REASON_SWITCHING_REFUSED}: plant {self.plant_id!r} may not declare "
                "`switching`; Lumen has no breaker command path and never will"
            )
        unknown = self.accepts - COMMANDABLE_CLASSES
        if unknown:
            raise ValueError(f"unknown command classes {sorted(unknown)} for plant {self.plant_id!r}")
        if self.read_only and self.accepts - {CommandClass.advisory}:
            raise ValueError(
                f"read-only plant {self.plant_id!r} may only accept advisory commands, "
                f"got {sorted(self.accepts)}"
            )

    def accepts_class(self, command_class: CommandClass) -> bool:
        return command_class in self.accepts


@runtime_checkable
class PlantPort(Protocol):
    """State in, commands out. The only thing a `LiveRunner` needs to know about a plant."""

    def capabilities(self) -> PlantCapabilities: ...

    def read_state(self, now: datetime) -> PlantSnapshot: ...

    def forecast(self, now: datetime, horizon_ticks: int) -> ForecastWindow: ...

    def apply(self, actions: Actions, *, commands: Sequence[PlantCommand]) -> ApplyReport: ...

    def close(self) -> None: ...


def advisory_for_switching(
    actions: Actions, *, now: datetime, prefix: str = "advise"
) -> tuple[PlantCommand, ...]:
    """Translates `Actions.forced_off_cells` into advisory work orders -- never switching commands.

    This is the single place the demotion happens, so there is exactly one line of code to audit.
    A controller that wants a cell shed gets an operator instruction saying so; whether a breaker
    moves is a human decision taken in the control room, on the control room's own systems.
    """
    return tuple(
        PlantCommand(
            command_id=f"{prefix}-shed-{cell_id}-{int(now.timestamp())}",
            command_class=CommandClass.advisory,
            asset_id=cell_id,
            payload={
                "kind": "shed_recommendation",
                "cell_id": cell_id,
                "text": f"Lumen recommends shedding cell {cell_id}. "
                "Operator action required -- Lumen does not operate breakers.",
                "tier_exempt": actions.tier_exempt,
            },
            issued_at=now,
        )
        for cell_id in sorted(actions.forced_off_cells)
    )


def switching_is_refused_by_construction() -> bool:
    """Documentation hook with teeth: True only while no plant can declare `switching`."""
    return CommandClass.switching not in COMMANDABLE_CLASSES
