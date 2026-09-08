from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FleetType(StrEnum):
    """Category of electric vehicles clustered per cell for the dispatch MILP."""

    private = "private"
    bus = "bus"
    van = "van"
    taxi = "taxi"


class EVCluster(BaseModel):
    """Aggregated EV fleet in one cell: the MILP dispatches clusters, not individual vehicles.

    `availability_by_hour` is the fraction (0-1) of the cluster plugged in and controllable at
    each hour of a 24-hour commute-pattern cycle; the engine tiles it over the scenario horizon.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    cell_id: str
    fleet_type: FleetType
    n_vehicles: int = Field(ge=0)
    capacity_kwh_total: float = Field(ge=0)
    p_charge_kw_total: float = Field(ge=0)
    p_discharge_kw_total: float = Field(ge=0)
    v2g_share: float = Field(ge=0, le=1)
    soc_mean: float = Field(ge=0, le=1)
    reserve_soc_mean: float = Field(ge=0, le=1)
    availability_by_hour: tuple[float, ...] = Field(min_length=24, max_length=24)

    @field_validator("availability_by_hour")
    @classmethod
    def _fractions_in_range(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if any(v < 0 or v > 1 for v in value):
            raise ValueError("availability_by_hour values must be within [0, 1]")
        return value


class Battery(BaseModel):
    """A stationary battery asset attached to a cell."""

    model_config = ConfigDict(frozen=True)

    id: str
    cell_id: str
    capacity_kwh: float = Field(ge=0)
    p_charge_kw: float = Field(ge=0)
    p_discharge_kw: float = Field(ge=0)
    soc: float = Field(ge=0, le=1)


class PV(BaseModel):
    """A curtailable PV asset attached to a cell."""

    model_config = ConfigDict(frozen=True)

    id: str
    cell_id: str
    capacity_kw: float = Field(ge=0)


class Genset(BaseModel):
    """A fuel-limited backup generator with a minimum-load operating constraint."""

    model_config = ConfigDict(frozen=True)

    id: str
    cell_id: str
    kw: float = Field(ge=0)
    fuel_hours: float = Field(ge=0)
    min_load_frac: float = Field(ge=0, le=1)
