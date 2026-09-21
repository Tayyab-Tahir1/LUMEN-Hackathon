"""The plant port's one hard guarantee: switching commands cannot be expressed (docs/LIVE.md §1)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from lumen_sim.engine.state import Actions
from lumen_sim.plant.port import (
    COMMANDABLE_CLASSES,
    ApplyReport,
    CommandClass,
    CommandResult,
    PlantCapabilities,
    PlantCommand,
    PlantSnapshot,
    PointQuality,
    Quality,
    SwitchingRefused,
    advisory_for_switching,
    switching_is_refused_by_construction,
)

NOW = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)


def test_switching_is_not_a_commandable_class():
    assert switching_is_refused_by_construction()
    assert CommandClass.switching not in COMMANDABLE_CLASSES


def test_capabilities_refuse_to_declare_switching():
    with pytest.raises(SwitchingRefused):
        PlantCapabilities("p", "d", accepts=frozenset({CommandClass.switching}))


def test_capabilities_refuse_unknown_classes():
    with pytest.raises(ValueError, match="unknown command classes"):
        PlantCapabilities("p", "d", accepts=frozenset({"nonsense"}))  # type: ignore[arg-type]


def test_read_only_plant_may_only_advise():
    with pytest.raises(ValueError, match="read-only"):
        PlantCapabilities("p", "d", accepts=frozenset({CommandClass.der_setpoint}), read_only=True)
    PlantCapabilities("p", "d", read_only=True)  # advisory-only is fine


def test_command_cannot_be_built_with_the_switching_class():
    with pytest.raises(SwitchingRefused):
        PlantCommand("c1", CommandClass.switching, "cell-1")


def test_forced_off_cells_become_advisory_work_orders():
    actions = Actions(forced_off_cells=frozenset({"cell-2", "cell-1"}))
    commands = advisory_for_switching(actions, now=NOW)

    assert [c.asset_id for c in commands] == ["cell-1", "cell-2"]
    assert {c.command_class for c in commands} == {CommandClass.advisory}
    assert all("does not operate breakers" in str(c.payload["text"]) for c in commands)


def test_advisory_for_switching_is_empty_when_nothing_is_shed():
    assert advisory_for_switching(Actions(), now=NOW) == ()


def test_apply_report_defaults_to_an_empty_action_set():
    report = ApplyReport(
        results=(
            CommandResult("c1", CommandClass.advisory, "cell-1", "advisory_only"),
            CommandResult("c2", CommandClass.der_setpoint, "ev-1", "rejected", reason="nope"),
        )
    )
    assert report.accepted == Actions()
    assert [r.command_id for r in report.rejected] == ["c2"]
    assert [r.command_id for r in report.by_status("advisory_only")] == ["c1"]


def test_snapshot_quality_counts_and_degrading_flag():
    rows = (
        PointQuality("weather.temp_c", Quality.good),
        PointQuality("cell.a.energised", Quality.stale, cell_id="a"),
        PointQuality("cell.b.energised", Quality.missing, cell_id="b"),
    )
    snapshot = PlantSnapshot(state=None, taken_at=NOW, quality=rows)  # type: ignore[arg-type]

    assert snapshot.quality_counts() == {"good": 1, "stale": 1, "missing": 1, "substituted": 0}
    assert [r.target for r in rows if r.is_degrading] == ["cell.a.energised", "cell.b.energised"]


def test_telemetry_age_is_none_before_anything_arrives():
    assert PlantSnapshot(state=None, taken_at=NOW).telemetry_age_s(NOW) is None  # type: ignore[arg-type]
