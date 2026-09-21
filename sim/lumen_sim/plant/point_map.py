"""Point map: external SCADA / CSMS tags -> model fields (docs/LIVE.md §2).

This YAML file is the *only* thing a city has to write to put its own system behind the port. It
is deliberately flat and boring: one row per point, validated eagerly with pydantic, with errors
that name the offending tag rather than a pydantic path.

    points:
      - tag: ELV.KESK.F12.STAT
        target: cell.kesklinna-c3.energised
        unit: bool
        max_age_s: 120
        substitute: model
        aliases: [Substation_KESK/CBR1.Pos.stVal]   # IEC 61850 / CIM name, documentation only

`target` grammar (the model side; see `TargetKind`):

| target                                  | value kind    | model field                          |
|-----------------------------------------|---------------|--------------------------------------|
| `cell.<id>.energised`                   | boolean       | `SimState.energised_cells`           |
| `cell.<id>.tier.<T>.demand_kw`          | power_kw      | `SimState.demand_by_cell[id][T]`     |
| `feeder.<a>-<b>.status`                 | boolean       | `SimState.damaged_edges` (False = damaged) |
| `ev_cluster.<id>.soc`                   | fraction      | `EVClusterRuntime.soc_mean`          |
| `battery.<id>.soc`                      | fraction      | `BatteryRuntime.soc`                 |
| `genset.<id>.fuel_kwh`                  | energy_kwh    | `GensetRuntime.fuel_kwh`             |
| `charger.<id>.status`                   | status        | OCPP connector status                |
| `grid.import_cap_kw`                    | power_kw      | `SimState.grid_import_cap_kw`        |
| `weather.temp_c`                        | temperature_c | `SimState.weather_now_c`             |

Everything is converted to the engine's SI-ish units on ingestion -- kW, kWh, degrees Celsius,
0-1 fractions -- so no downstream code ever asks what unit a number is in.

A feeder pair written `a-b` is ambiguous when cell ids themselves contain `-` (they do:
`haabersti-c0`). It is resolved against the city's real edge list in `validate_against_city`; write
`feeder.<a>~<b>.status` to be explicit when more than one split matches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from lumen_sim.domain import City, Tier

__all__ = [
    "PointMap",
    "PointMapError",
    "PointSpec",
    "ParsedTarget",
    "TargetKind",
    "ValueKind",
    "convert_to_si",
]


#: Ceiling on a point map's source text. A real city's map is a few tens of kilobytes.
MAX_POINT_MAP_BYTES = 256 * 1024
#: Ceiling on rows in one map. Tallinn's whole city is ~120 cells x a handful of points each.
MAX_POINTS = 20_000


class PointMapError(ValueError):
    """Any point-map problem, phrased in terms of the tag the city wrote."""


class _NoAliasLoader(yaml.SafeLoader):
    """`SafeLoader` that refuses YAML aliases.

    `safe_load` already precludes arbitrary object construction, but it still expands anchors and
    aliases, so a few kilobytes of nested references can expand into gigabytes ("billion laughs").
    A point map is a flat list of rows and never needs an alias, so the cheapest complete fix is
    to refuse them outright.
    """

    def compose_node(self, parent, index):  # noqa: ANN001, ANN201 -- PyYAML's own signature
        if self.check_event(yaml.events.AliasEvent):
            event = self.peek_event()
            raise PointMapError(
                f"point map uses a YAML alias (*{event.anchor}) at line "
                f"{event.start_mark.line + 1}; aliases are not accepted"
            )
        return super().compose_node(parent, index)


def _first_problem(exc: ValidationError) -> str:
    """Pydantic wraps a validator's own exception; dig the message back out so a city engineer
    sees `tag 'HOSP.GEN1.TANK': unit 'mw' does not fit ...` and not a pydantic error dump."""
    errors = exc.errors()
    if not errors:
        return str(exc)
    message = str(errors[0].get("msg", exc))
    return message.removeprefix("Value error, ")


class _LoadableModel(BaseModel):
    """Mixin: `load()` raises `PointMapError` where `model_validate` raises `ValidationError`."""

    @classmethod
    def load(cls, data: Any):
        try:
            return cls.model_validate(data)
        except ValidationError as exc:
            raise PointMapError(_first_problem(exc)) from exc


class TargetKind(StrEnum):
    cell_energised = "cell_energised"
    cell_tier_demand_kw = "cell_tier_demand_kw"
    feeder_status = "feeder_status"
    ev_cluster_soc = "ev_cluster_soc"
    battery_soc = "battery_soc"
    genset_fuel_kwh = "genset_fuel_kwh"
    charger_status = "charger_status"
    grid_import_cap_kw = "grid_import_cap_kw"
    weather_temp_c = "weather_temp_c"


class ValueKind(StrEnum):
    power_kw = "power_kw"
    energy_kwh = "energy_kwh"
    temperature_c = "temperature_c"
    fraction = "fraction"
    boolean = "boolean"
    status = "status"


VALUE_KIND_BY_TARGET: dict[TargetKind, ValueKind] = {
    TargetKind.cell_energised: ValueKind.boolean,
    TargetKind.cell_tier_demand_kw: ValueKind.power_kw,
    TargetKind.feeder_status: ValueKind.boolean,
    TargetKind.ev_cluster_soc: ValueKind.fraction,
    TargetKind.battery_soc: ValueKind.fraction,
    TargetKind.genset_fuel_kwh: ValueKind.energy_kwh,
    TargetKind.charger_status: ValueKind.status,
    TargetKind.grid_import_cap_kw: ValueKind.power_kw,
    TargetKind.weather_temp_c: ValueKind.temperature_c,
}

#: unit -> multiplier into the engine's unit for that value kind.
_UNITS_BY_VALUE_KIND: dict[ValueKind, dict[str, float]] = {
    ValueKind.power_kw: {"w": 1e-3, "kw": 1.0, "mw": 1e3},
    ValueKind.energy_kwh: {"wh": 1e-3, "kwh": 1.0, "mwh": 1e3},
    ValueKind.temperature_c: {"c": 1.0, "k": 1.0, "f": 1.0},  # offsets handled in convert_to_si
    ValueKind.fraction: {"fraction": 1.0, "percent": 0.01},
    ValueKind.boolean: {"bool": 1.0},
    ValueKind.status: {"status": 1.0},
}

SubstitutePolicy = Literal["last_good", "model", "fail"]

_TIER_ALTERNATION = "|".join(t.value for t in Tier)
_PATTERNS: tuple[tuple[re.Pattern[str], TargetKind], ...] = (
    (re.compile(r"^cell\.(?P<entity>.+)\.tier\.(?P<tier>" + _TIER_ALTERNATION + r")\.demand_kw$"),
     TargetKind.cell_tier_demand_kw),
    (re.compile(r"^cell\.(?P<entity>.+)\.energised$"), TargetKind.cell_energised),
    (re.compile(r"^feeder\.(?P<entity>.+)\.status$"), TargetKind.feeder_status),
    (re.compile(r"^ev_cluster\.(?P<entity>.+)\.soc$"), TargetKind.ev_cluster_soc),
    (re.compile(r"^battery\.(?P<entity>.+)\.soc$"), TargetKind.battery_soc),
    (re.compile(r"^genset\.(?P<entity>.+)\.fuel_kwh$"), TargetKind.genset_fuel_kwh),
    (re.compile(r"^charger\.(?P<entity>.+)\.status$"), TargetKind.charger_status),
    (re.compile(r"^grid\.import_cap_kw$"), TargetKind.grid_import_cap_kw),
    (re.compile(r"^weather\.temp_c$"), TargetKind.weather_temp_c),
)

FEEDER_EXPLICIT_SEPARATOR = "~"


@dataclass(frozen=True)
class ParsedTarget:
    """A `target` string, decomposed. `feeder_a`/`feeder_b` stay `None` until a city resolves them."""

    raw: str
    kind: TargetKind
    entity_id: str | None = None
    tier: Tier | None = None
    feeder_a: str | None = None
    feeder_b: str | None = None

    @property
    def value_kind(self) -> ValueKind:
        return VALUE_KIND_BY_TARGET[self.kind]

    @property
    def edge_key(self) -> frozenset[str] | None:
        if self.feeder_a is None or self.feeder_b is None:
            return None
        return frozenset({self.feeder_a, self.feeder_b})


#: The unit a target is assumed to already be in when a point does not declare one.
CANONICAL_UNIT: dict[ValueKind, str] = {
    ValueKind.power_kw: "kw",
    ValueKind.energy_kwh: "kwh",
    ValueKind.temperature_c: "c",
    ValueKind.fraction: "fraction",
    ValueKind.boolean: "bool",
    ValueKind.status: "status",
}


@lru_cache(maxsize=4096)
def parse_target(target: str) -> ParsedTarget:
    for pattern, kind in _PATTERNS:
        match = pattern.match(target)
        if match is None:
            continue
        groups = match.groupdict()
        entity = groups.get("entity")
        tier = Tier(groups["tier"]) if groups.get("tier") else None
        if kind is TargetKind.feeder_status and entity and FEEDER_EXPLICIT_SEPARATOR in entity:
            a, _, b = entity.partition(FEEDER_EXPLICIT_SEPARATOR)
            return ParsedTarget(target, kind, entity_id=entity, feeder_a=a, feeder_b=b)
        return ParsedTarget(target, kind, entity_id=entity, tier=tier)
    raise PointMapError(
        f"unknown target {target!r}; supported shapes: "
        "cell.<id>.energised, cell.<id>.tier.<T>.demand_kw, feeder.<a>-<b>.status, "
        "ev_cluster.<id>.soc, battery.<id>.soc, genset.<id>.fuel_kwh, charger.<id>.status, "
        "grid.import_cap_kw, weather.temp_c"
    )


def convert_to_si(value: Any, spec: PointSpec) -> float | bool | str:
    """`scale`/`offset` then the unit conversion, into kW / kWh / degC / 0-1 / bool / str."""
    kind = spec.parsed.value_kind
    if kind is ValueKind.status:
        return str(value)
    if kind is ValueKind.boolean:
        return _as_bool(value)

    try:
        numeric = float(value) * spec.scale + spec.offset
    except (TypeError, ValueError) as exc:
        raise PointMapError(f"tag {spec.tag!r}: {value!r} is not numeric for {spec.target!r}") from exc

    if kind is ValueKind.temperature_c:
        return _temperature_to_celsius(numeric, spec.unit)
    converted = numeric * _UNITS_BY_VALUE_KIND[kind][spec.unit]
    if kind is ValueKind.fraction:
        return min(1.0, max(0.0, converted))
    return converted


_TRUE_TOKENS = frozenset({"1", "true", "yes", "on", "closed", "energised", "energized", "good"})
_FALSE_TOKENS = frozenset({"0", "false", "no", "off", "open", "de-energised", "de-energized", "bad"})


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value != 0
    token = str(value).strip().lower()
    if token in _TRUE_TOKENS:
        return True
    if token in _FALSE_TOKENS:
        return False
    raise PointMapError(f"{value!r} is not a recognised boolean (try 1/0, true/false, closed/open)")


def _temperature_to_celsius(value: float, unit: str) -> float:
    if unit == "k":
        return value - 273.15
    if unit == "f":
        return (value - 32.0) * 5.0 / 9.0
    return value


class PointSpec(_LoadableModel):
    """One telemetry point. Frozen: a point map is configuration, not state."""

    model_config = ConfigDict(frozen=True)

    tag: str = Field(min_length=1)
    target: str = Field(min_length=1)
    source: str = "scada"
    scale: float = 1.0
    offset: float = 0.0
    #: Omit it and the point is assumed to already be in the target's canonical unit
    #: (kW, kWh, degC, 0-1 fraction, bool, status) -- see `CANONICAL_UNIT`.
    unit: str = ""
    max_age_s: float = Field(default=900.0, gt=0)
    substitute: SubstitutePolicy = "model"
    #: CIM / IEC 61850 names for the same signal. Documentation only -- nothing resolves them.
    aliases: tuple[str, ...] = ()

    @model_validator(mode="before")
    @classmethod
    def _default_unit_from_target(cls, data: Any) -> Any:
        """Fills in the target's canonical unit when the point declares none, and normalises the
        spelling (`kW`, `°C`, `Percent` all arrive from real exports)."""
        if not isinstance(data, dict):
            return data
        filled = dict(data)
        unit = str(filled.get("unit") or "").strip().lower().replace("\u00b0", "")
        if not unit:
            try:
                unit = CANONICAL_UNIT[parse_target(str(filled.get("target", ""))).value_kind]
            except PointMapError:
                unit = ""  # the target itself is wrong; let `_check_target_and_unit` say so
        filled["unit"] = unit
        return filled

    @model_validator(mode="after")
    def _check_target_and_unit(self) -> PointSpec:
        parsed = parse_target(self.target)
        allowed = _UNITS_BY_VALUE_KIND[parsed.value_kind]
        if self.unit not in allowed:
            raise PointMapError(
                f"tag {self.tag!r}: unit {self.unit!r} does not fit target {self.target!r} "
                f"({parsed.value_kind.value}); use one of {sorted(allowed)}"
            )
        return self

    @property
    def parsed(self) -> ParsedTarget:
        return parse_target(self.target)

    def with_feeder(self, a: str, b: str) -> PointSpec:
        """A copy whose feeder pair has been resolved against a real city edge."""
        return self.model_copy(update={"target": f"feeder.{a}{FEEDER_EXPLICIT_SEPARATOR}{b}.status"})


class PointMap(_LoadableModel):
    """A city's whole point map. `city_id` is advisory -- `validate_against_city` is the real check."""

    model_config = ConfigDict(frozen=True)

    city_id: str | None = None
    description: str | None = None
    points: tuple[PointSpec, ...] = ()

    @model_validator(mode="after")
    def _no_duplicates(self) -> PointMap:
        if len(self.points) > MAX_POINTS:
            raise PointMapError(f"{len(self.points)} points exceeds the {MAX_POINTS} limit")
        _reject_duplicates("tag", [p.tag for p in self.points])
        _reject_duplicates("target", [p.target for p in self.points])
        return self

    @classmethod
    def from_yaml_text(cls, text: str) -> PointMap:
        """Parses a point map from YAML **text**. Never touches the filesystem.

        This is what anything handling untrusted input must call: `from_yaml` guesses whether its
        argument is a path, and a request body that happened to end in `.yaml` would otherwise be
        read off the server's disk. Aliases are refused (`_NoAliasLoader`) -- a point map has no
        use for them and they are the classic YAML amplification vector.
        """
        if len(text) > MAX_POINT_MAP_BYTES:
            raise PointMapError(
                f"point map is {len(text)} bytes; the limit is {MAX_POINT_MAP_BYTES}"
            )
        try:
            raw = yaml.load(text, Loader=_NoAliasLoader)  # noqa: S506 -- SafeLoader subclass
        except yaml.YAMLError as exc:
            raise PointMapError(f"point map is not valid YAML: {exc}") from exc
        if not isinstance(raw, dict):
            raise PointMapError("point map must be a YAML mapping with a `points:` list")
        return cls.load(raw)

    @classmethod
    def from_yaml(cls, source: str | Path) -> PointMap:
        """Loads from a path **or** a YAML string, guessing which.

        Convenient for the CLI and for tests; never call it on anything a client sent -- use
        `from_yaml_text`, which cannot be tricked into reading a file.
        """
        text = Path(source).read_text() if _looks_like_path(source) else str(source)
        return cls.from_yaml_text(text)

    def by_tag(self) -> dict[str, PointSpec]:
        return {p.tag: p for p in self.points}

    def targets_of_kind(self, kind: TargetKind) -> tuple[PointSpec, ...]:
        return tuple(p for p in self.points if p.parsed.kind is kind)

    def validate_against_city(self, city: City, *, asset_ids: frozenset[str] = frozenset()) -> PointMap:
        """Resolves feeder pairs and rejects points naming things this city does not have.

        `asset_ids` is the DER fleet's ids (EV clusters, batteries, gensets, chargers); pass it to
        catch a typo'd asset id at load time instead of silently never matching at run time. Empty
        skips the asset check, for a map validated before the fleet is built.
        """
        cell_ids = frozenset(c.id for c in city.cells)
        edge_keys = frozenset(frozenset({e.a, e.b}) for e in city.edges)
        resolved: list[PointSpec] = []
        for spec in self.points:
            parsed = spec.parsed
            if parsed.kind in (TargetKind.cell_energised, TargetKind.cell_tier_demand_kw):
                _require(parsed.entity_id in cell_ids, spec, f"unknown cell {parsed.entity_id!r}")
                resolved.append(spec)
            elif parsed.kind is TargetKind.feeder_status:
                resolved.append(_resolve_feeder(spec, parsed, edge_keys))
            elif asset_ids and parsed.kind in _ASSET_TARGETS:
                _require(parsed.entity_id in asset_ids, spec, f"unknown asset {parsed.entity_id!r}")
                resolved.append(spec)
            else:
                resolved.append(spec)
        return self.model_copy(update={"points": tuple(resolved), "city_id": city.id})


_ASSET_TARGETS = frozenset(
    {
        TargetKind.ev_cluster_soc,
        TargetKind.battery_soc,
        TargetKind.genset_fuel_kwh,
        TargetKind.charger_status,
    }
)


def _resolve_feeder(spec: PointSpec, parsed: ParsedTarget, edge_keys: frozenset[frozenset[str]]):
    if parsed.edge_key is not None:
        _require(parsed.edge_key in edge_keys, spec, f"unknown feeder {parsed.entity_id!r}")
        return spec
    raw = parsed.entity_id or ""
    candidates = [
        (raw[:i], raw[i + 1 :])
        for i, char in enumerate(raw)
        if char == "-" and frozenset({raw[:i], raw[i + 1 :]}) in edge_keys
    ]
    if not candidates:
        raise PointMapError(
            f"tag {spec.tag!r}: no feeder edge in this city matches {raw!r}; "
            f"expected `feeder.<cell-a>-<cell-b>.status` between two adjacent cells"
        )
    if len(candidates) > 1:
        pairs = ", ".join(f"{a}{FEEDER_EXPLICIT_SEPARATOR}{b}" for a, b in candidates)
        raise PointMapError(
            f"tag {spec.tag!r}: {raw!r} is ambiguous ({pairs}); "
            f"write it explicitly as `feeder.<a>{FEEDER_EXPLICIT_SEPARATOR}<b>.status`"
        )
    return spec.with_feeder(*candidates[0])


def _require(condition: bool, spec: PointSpec, problem: str) -> None:
    if not condition:
        raise PointMapError(f"tag {spec.tag!r} -> {spec.target!r}: {problem}")


def _reject_duplicates(label: str, values: list[str]) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise PointMapError(f"duplicate {label} {value!r} in the point map")
        seen.add(value)


def _looks_like_path(source: str | Path) -> bool:
    if isinstance(source, Path):
        return True
    return "\n" not in source and source.strip().endswith((".yaml", ".yml"))


def _main(argv: list[str] | None = None) -> int:
    """`python -m lumen_sim.plant.point_map <file.yaml> [--city <id>]` -- validate a city's map.

    Exit 0 and a per-target summary, or exit 1 and the first problem, named by tag.
    """
    import argparse

    parser = argparse.ArgumentParser(description="Validate a Lumen point map.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--city", default=None, help="city pack id to resolve ids against")
    args = parser.parse_args(argv)
    try:
        point_map = PointMap.from_yaml(args.path)
        if args.city:
            from lumen_sim.data.loaders import load_city

            point_map = point_map.validate_against_city(load_city(args.city))
    except PointMapError as exc:
        print(f"INVALID: {exc}")
        return 1
    for spec in point_map.points:
        print(f"  {spec.tag:<32} -> {spec.target:<48} {spec.unit:<8} max_age={spec.max_age_s:g}s")
    print(f"OK: {len(point_map.points)} points, city_id={point_map.city_id}")
    return 0


if __name__ == "__main__":  # pragma: no cover -- CLI entry point
    raise SystemExit(_main())
