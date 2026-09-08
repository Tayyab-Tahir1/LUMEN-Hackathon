from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .sites import Site


class Cell(BaseModel):
    """A resilience cell: the smallest switchable unit of the feeder graph (~500-3000 inhabitants).

    `group_id` is the Lviv-style rotating-outage group ("3.2" = group 3, subgroup 2), used by the
    rotating scheduler in S2. `breaker_closed` and `energised` are the current grid-connection state;
    both default to the normal (fully energised) baseline in a freshly loaded snapshot.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    district_id: str
    group_id: str
    polygon: dict[str, Any]
    centroid_lat: float = Field(ge=-90, le=90)
    centroid_lon: float = Field(ge=-180, le=180)
    population_estimate: int = Field(ge=0)
    breaker_closed: bool
    energised: bool
    site_ids: tuple[str, ...] = Field(default_factory=tuple)


class FeederEdge(BaseModel):
    """A directed feeder link between two cells, with a power-transfer capacity."""

    model_config = ConfigDict(frozen=True)

    a: str
    b: str
    cap_kw: float = Field(ge=0)
    energised: bool


class District(BaseModel):
    """An administrative district (Tallinn linnaosa, Lviv rayon, Valencia district) grouping cells."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    polygon: dict[str, Any] | None = None
    cell_ids: tuple[str, ...] = Field(default_factory=tuple)


class City(BaseModel):
    """The full twin for one city: districts, cells, sites and feeder edges."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    bbox: tuple[float, float, float, float]
    districts: tuple[District, ...]
    cells: tuple[Cell, ...]
    sites: tuple[Site, ...]
    edges: tuple[FeederEdge, ...]
    fetched_bbox: tuple[float, float, float, float] | None = None
