"""Command sinks: where an approved command actually goes (docs/LIVE.md §1).

Three sinks, in the order a pilot enables them:

- `AdvisorySink` -- an operator queue. Default, and the only sink a read-only plant has. Nothing
  leaves the building; a human reads the proposal and acts on their own systems.
- `OcppSink` -- builds an OCPP 2.x `SetChargingProfile` from the engine's signed cluster setpoint
  using `data/chargers.py` (the same disaggregation the simulator uses), and posts it to a CSMS.
  **Dry-run by default**: it returns the exact payload it would have sent without opening a socket,
  so a city can inspect a full day of real commands before anything is live.
- `WebhookSink` -- a generic JSON POST, for a city whose own middleware wants the commands.

A sink never decides *whether* a command may be sent -- `plant/safety.py` did that already. A sink
only reports what happened to it.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from lumen_sim.data.chargers import Charger, ChargerStatus
from lumen_sim.domain import EVCluster
from lumen_sim.engine.charger_fleet import ChargerFleet
from lumen_sim.plant.port import CommandClass, CommandResult, PlantCommand

logger = logging.getLogger(__name__)

__all__ = [
    "AdvisorySink",
    "CommandSink",
    "OcppSink",
    "WebhookSink",
    "aggregate_charger_fleets",
]

#: How many advisories the operator queue keeps before the oldest fall off.
ADVISORY_QUEUE_MAX = 500
#: Seconds to wait on a CSMS or webhook before giving up on one command.
SEND_TIMEOUT_S = 5.0


class CommandSink(Protocol):
    name: str
    classes: frozenset[CommandClass]

    def send(self, command: PlantCommand) -> CommandResult: ...

    def addressable_asset_ids(self) -> frozenset[str] | None:
        """Which assets this sink can reach, or `None` for "any".

        A plant publishes the union of its sinks' answers as
        `PlantCapabilities.commandable_asset_ids`, so the safety gate can refuse a command with a
        reason instead of handing it to a sink that has nowhere to send it.
        """


@dataclass
class AdvisorySink:
    """An operator queue. Every command that reaches it is recorded, never transmitted."""

    name: str = "advisory"
    classes: frozenset[CommandClass] = frozenset({CommandClass.advisory})
    queue: deque[PlantCommand] = field(default_factory=lambda: deque(maxlen=ADVISORY_QUEUE_MAX))

    def send(self, command: PlantCommand) -> CommandResult:
        self.queue.append(command)
        return CommandResult(
            command_id=command.command_id,
            command_class=command.command_class,
            asset_id=command.asset_id,
            status="advisory_only",
            reason="queued for operator approval",
            sink=self.name,
            at=command.issued_at or datetime.now(UTC),
            payload=dict(command.payload),
        )

    def addressable_asset_ids(self) -> frozenset[str] | None:
        return None  # an operator can be told about anything

    def pending(self) -> list[PlantCommand]:
        return list(self.queue)

    def clear(self) -> None:
        self.queue.clear()


@dataclass
class OcppSink:
    """Signed cluster setpoint -> per-charger `SetChargingProfile`.

    `fleets_by_cluster` is the physical charge points behind each EV cluster. Build it from the
    CSMS's own charge-point list once the `charger.<id>.status` points are mapped; until then
    `aggregate_charger_fleets` synthesises one aggregate charge point per cluster, which produces
    a correctly-shaped payload at the cluster's real rating.
    """

    fleets_by_cluster: dict[str, ChargerFleet] = field(default_factory=dict)
    csms_url: str | None = None
    api_token: str | None = None
    dry_run: bool = True
    name: str = "ocpp"
    classes: frozenset[CommandClass] = frozenset({CommandClass.der_setpoint})
    sent: list[dict] = field(default_factory=list)

    def send(self, command: PlantCommand) -> CommandResult:
        setpoint_kw = float(command.payload.get("setpoint_kw", 0.0))  # type: ignore[arg-type]
        profiles = self._profiles(command.asset_id, setpoint_kw)
        payload = {
            "messageType": "SetChargingProfile",
            "clusterId": command.asset_id,
            "clusterSetpointKw": setpoint_kw,
            "chargingProfiles": profiles,
        }
        self.sent.append(payload)
        at = command.issued_at or datetime.now(UTC)
        if not profiles:
            return self._result(
                command, "rejected", "no dispatchable charge point in this cluster", payload, at
            )
        if self.dry_run or not self.csms_url:
            return self._result(
                command, "sent", "dry run -- payload built, nothing transmitted", payload, at
            )
        return self._post(command, payload, at)

    def addressable_asset_ids(self) -> frozenset[str] | None:
        """Only the EV clusters this CSMS has charge points for -- not batteries, not gensets."""
        return frozenset(self.fleets_by_cluster)

    def _profiles(self, cluster_id: str, setpoint_kw: float) -> list[dict]:
        fleet = self.fleets_by_cluster.get(cluster_id)
        if fleet is None:
            return []
        commanded = fleet.commanded(setpoint_kw)
        return [
            {
                # OCPP 2.x ChargingProfile: a single TxDefaultProfile period at the commanded
                # limit. Negative = discharge (V2G), matching `Charger.setpoint_kw`'s convention.
                "evseId": charger.id,
                "chargingProfile": {
                    "id": 1,
                    "stackLevel": 0,
                    "chargingProfilePurpose": "TxDefaultProfile",
                    "chargingProfileKind": "Absolute",
                    "chargingSchedule": [
                        {
                            "chargingRateUnit": "W",
                            "chargingSchedulePeriod": [
                                {"startPeriod": 0, "limit": round(charger.setpoint_kw * 1000.0, 1)}
                            ],
                        }
                    ],
                },
            }
            for charger in commanded.chargers
            if charger.setpoint_kw != 0.0
        ]

    def _post(self, command: PlantCommand, payload: dict, at: datetime) -> CommandResult:
        import httpx

        headers = {"Authorization": f"Bearer {self.api_token}"} if self.api_token else {}
        try:
            response = httpx.post(
                self.csms_url, json=payload, headers=headers, timeout=SEND_TIMEOUT_S
            )
        except Exception as exc:  # noqa: BLE001 -- a CSMS outage is a rejection, not a crash
            logger.warning("CSMS %s unreachable: %s", self.csms_url, exc)
            return self._result(command, "rejected", f"csms unreachable: {exc}", payload, at)
        if response.status_code >= 400:
            return self._result(
                command, "rejected", f"csms returned {response.status_code}", payload, at
            )
        return self._result(command, "acknowledged", None, payload, at)

    @staticmethod
    def _result(command, status, reason, payload, at) -> CommandResult:
        return CommandResult(
            command_id=command.command_id,
            command_class=command.command_class,
            asset_id=command.asset_id,
            status=status,
            reason=reason,
            sink="ocpp",
            at=at,
            payload=payload,
        )


@dataclass
class WebhookSink:
    """Generic JSON POST of the whole command, for a city's own middleware."""

    url: str | None = None
    api_token: str | None = None
    dry_run: bool = True
    name: str = "webhook"
    classes: frozenset[CommandClass] = frozenset(
        {CommandClass.advisory, CommandClass.der_setpoint}
    )
    sent: list[dict] = field(default_factory=list)

    def addressable_asset_ids(self) -> frozenset[str] | None:
        return None  # a city's own middleware decides what it can reach

    def send(self, command: PlantCommand) -> CommandResult:
        body = {
            "command_id": command.command_id,
            "command_class": command.command_class.value,
            "asset_id": command.asset_id,
            "payload": command.payload,
            "issued_at": command.issued_at.isoformat() if command.issued_at else None,
        }
        self.sent.append(body)
        at = command.issued_at or datetime.now(UTC)
        if self.dry_run or not self.url:
            return CommandResult(
                command.command_id, command.command_class, command.asset_id, "sent",
                "dry run -- payload built, nothing transmitted", self.name, at, body,
            )
        import httpx

        headers = {"Authorization": f"Bearer {self.api_token}"} if self.api_token else {}
        try:
            response = httpx.post(self.url, json=body, headers=headers, timeout=SEND_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(
                command.command_id, command.command_class, command.asset_id, "rejected",
                f"webhook unreachable: {exc}", self.name, at, body,
            )
        status = "acknowledged" if response.status_code < 400 else "rejected"
        reason = None if status == "acknowledged" else f"webhook returned {response.status_code}"
        return CommandResult(
            command.command_id, command.command_class, command.asset_id, status, reason,
            self.name, at, body,
        )


def aggregate_charger_fleets(
    clusters: Sequence[EVCluster], *, connected: bool = True
) -> dict[str, ChargerFleet]:
    """One aggregate charge point per EV cluster, at the cluster's own rating.

    A stand-in for the CSMS's real charge-point list: it makes the OCPP payload correctly shaped
    and correctly sized before a city has mapped its `charger.<id>.status` points, and it is
    replaced wholesale the moment they do. Rated at the larger of the cluster's charge and
    discharge power, since `Charger.max_kw` bounds the signed setpoint in both directions.
    """
    return {
        cluster.id: ChargerFleet(
            cluster_id=cluster.id,
            cell_id=cluster.cell_id,
            chargers=(
                Charger(
                    id=f"{cluster.id}-cp0",
                    cell_id=cluster.cell_id,
                    max_kw=max(cluster.p_charge_kw_total, cluster.p_discharge_kw_total),
                    status=ChargerStatus.AVAILABLE,
                    connected=connected,
                ),
            ),
        )
        for cluster in clusters
    }
