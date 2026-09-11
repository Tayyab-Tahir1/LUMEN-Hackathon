"""OCPP-shaped charger simulator: individual chargers plus cluster aggregation/disaggregation.

Mirrors the subset of OCPP 2.x message semantics Lumen actually needs (BootNotification,
StatusNotification, TransactionEvent, SetChargingProfile with a signed limit) so a real charger
backend can be swapped in later without changing the engine's interface. `Charger` is an immutable
snapshot; every "apply" function returns a new instance rather than mutating in place.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum


class ChargerStatus(StrEnum):
    """Subset of the OCPP 2.x StatusNotification `connectorStatus` enum this simulator uses."""

    AVAILABLE = "Available"
    PREPARING = "Preparing"
    CHARGING = "Charging"
    SUSPENDED_EVSE = "SuspendedEVSE"
    FINISHING = "Finishing"
    FAULTED = "Faulted"


@dataclass(frozen=True)
class Charger:
    """One physical charge point. `setpoint_kw` is signed: negative means discharge (V2G)."""

    id: str
    cell_id: str
    max_kw: float
    status: ChargerStatus = ChargerStatus.AVAILABLE
    connected: bool = False
    setpoint_kw: float = 0.0

    @property
    def charge_kw(self) -> float:
        return max(0.0, self.setpoint_kw)

    @property
    def discharge_kw(self) -> float:
        return max(0.0, -self.setpoint_kw)


def apply_boot_notification(charger_id: str, cell_id: str, max_kw: float) -> Charger:
    """OCPP BootNotification: registers a new charger, initially available and unplugged."""
    return Charger(id=charger_id, cell_id=cell_id, max_kw=max_kw)


def apply_status_notification(charger: Charger, status: ChargerStatus) -> Charger:
    """OCPP StatusNotification: updates connector status."""
    return replace(charger, status=status)


def apply_transaction_event(charger: Charger, connected: bool) -> Charger:
    """OCPP TransactionEvent (Started/Ended): a vehicle plugs in or unplugs.

    Unplugging always zeroes the setpoint -- a disconnected charger cannot deliver power.
    """
    if connected:
        return replace(charger, connected=True)
    return replace(charger, connected=False, setpoint_kw=0.0)


def set_charging_profile(charger: Charger, limit_kw: float) -> Charger:
    """OCPP SetChargingProfile: sets a signed power limit, clamped to the charger's rating.

    A disconnected charger cannot be commanded (no vehicle to charge or discharge); its setpoint
    is forced to zero regardless of the requested limit.
    """
    if not charger.connected:
        return replace(charger, setpoint_kw=0.0)
    clamped = max(-charger.max_kw, min(charger.max_kw, limit_kw))
    return replace(charger, setpoint_kw=clamped)


def aggregate_to_cluster_kw(chargers: tuple[Charger, ...]) -> float:
    """Sums a fleet's individual setpoints into the cluster-level kW the engine dispatches."""
    return sum(c.setpoint_kw for c in chargers)


def _headroom_kw(charger: Charger) -> float:
    """Remaining dispatchable power (M7): `max_kw - setpoint_kw`, not the full nameplate rating,
    so a charger already carrying part of this tick's commitment doesn't get double-counted.
    """
    return max(0.0, charger.max_kw - charger.setpoint_kw)


def disaggregate_cluster_setpoint(
    chargers: tuple[Charger, ...], cluster_setpoint_kw: float
) -> tuple[Charger, ...]:
    """Splits a cluster-level setpoint across connected, non-faulted chargers proportionally to
    real remaining headroom (M7).

    Disconnected or `FAULTED` chargers are left at zero. If the requested cluster setpoint exceeds
    total headroom, every eligible charger is pushed to its own max (clamped), which sums to less
    than `cluster_setpoint_kw` -- the caller (engine) is expected to have already capped its
    request at the cluster's advertised capacity.
    """
    eligible = [c for c in chargers if c.connected and c.status != ChargerStatus.FAULTED]
    total_headroom = sum(_headroom_kw(c) for c in eligible)
    if not eligible or total_headroom <= 0:
        return tuple(c if c in eligible else replace(c, setpoint_kw=0.0) for c in chargers)

    shares: dict[str, float] = {}
    distributed = 0.0
    for i, c in enumerate(eligible):
        if i == len(eligible) - 1:
            share = cluster_setpoint_kw - distributed
        else:
            share = cluster_setpoint_kw * (_headroom_kw(c) / total_headroom)
        clamped = max(-c.max_kw, min(c.max_kw, share))
        shares[c.id] = clamped
        distributed += clamped

    return tuple(
        replace(c, setpoint_kw=shares[c.id]) if c.id in shares else replace(c, setpoint_kw=0.0)
        for c in chargers
    )
