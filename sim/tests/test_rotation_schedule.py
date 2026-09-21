"""Unit tests for the S8 rotation-timetable derivation (docs/API.md "Rotation timetable"):
compressing a run's real per-tick served/shed history (`TickRecord.cells`) into per-group
on/reduced/off blocks.

Bug-fix regression coverage (Opus review HIGH #6): the old derivation read
`TickRecord.forced_off_cell_ids` -- a controller's own self-report -- which `lumen_milp` never
populates at all, and which Lviv's `tier_exempt` scenarios listed a partially-served cell under
as fully "off". `test_lumen_milp_style_ticks_with_empty_forced_off_list_still_derive_off` and
`test_tier_exempt_style_partial_tier_service_is_reduced_not_off` pin exactly those two cases."""

from __future__ import annotations

from datetime import datetime, timedelta

from lumen_sim.engine.records import CellTierRecord, TickRecord
from lumen_sim.engine.rotation_schedule import group_schedule_blocks

START = datetime(2026, 1, 15, 0, 0)


def _row(cell_id: str, served_kw: float, shed_kw: float, tier: str = "T3") -> CellTierRecord:
    return CellTierRecord(
        cell_id=cell_id, tier=tier, essential_served_kw=served_kw, essential_shed_kw=shed_kw,
        comfort_served_kw=0.0, comfort_shed_kw=0.0,
    )


def _tick(tick: int, rows: list[CellTierRecord], forced_off: list[str] | None = None) -> TickRecord:
    # `forced_off_cell_ids`/`tier_exempt` are set to obviously-wrong values by default (empty list,
    # never exempt) precisely to prove the derivation no longer reads them at all -- state must
    # come entirely from `rows` (the real served/shed data).
    return TickRecord(
        tick=tick, timestamp=START + timedelta(minutes=15 * tick), temperature_c=-25.0,
        energised_cell_ids=[], forced_off_cell_ids=forced_off or [], tier_exempt=False,
        damaged_edges=[], islands=[], cells=rows, der=[], planned_vs_applied=[], charger_commands=[],
        alerts=[], import_cap_shed_kw=0.0,
    )


def _on(cell_id: str) -> CellTierRecord:
    return _row(cell_id, served_kw=10.0, shed_kw=0.0)


def _off(cell_id: str) -> CellTierRecord:
    return _row(cell_id, served_kw=0.0, shed_kw=10.0)


def _reduced(cell_id: str) -> CellTierRecord:
    return _row(cell_id, served_kw=5.0, shed_kw=5.0)


def test_empty_cell_ids_returns_no_blocks():
    ticks = [_tick(0, [])]
    assert group_schedule_blocks(ticks, frozenset()) == []


def test_no_ticks_returns_no_blocks():
    assert group_schedule_blocks([], frozenset({"c1"})) == []


def test_all_on_is_one_block():
    ticks = [_tick(t, [_on("c1"), _on("c2")]) for t in range(4)]
    blocks = group_schedule_blocks(ticks, frozenset({"c1", "c2"}))
    assert len(blocks) == 1
    assert blocks[0].state == "on"
    assert blocks[0].start_tick == 0
    assert blocks[0].end_tick == 3
    assert blocks[0].fraction_off_at_start == 0.0


def test_majority_off_flips_state_and_compresses_into_blocks():
    cell_ids = frozenset({"c1", "c2"})
    ticks = [
        _tick(0, [_on("c1"), _on("c2")]),
        _tick(1, [_on("c1"), _on("c2")]),
        _tick(2, [_off("c1"), _off("c2")]),  # both off -> majority off
        _tick(3, [_off("c1"), _off("c2")]),
        _tick(4, [_on("c1"), _on("c2")]),
    ]
    blocks = group_schedule_blocks(ticks, cell_ids)
    assert len(blocks) == 3
    assert (blocks[0].state, blocks[0].start_tick, blocks[0].end_tick) == ("on", 0, 1)
    assert (blocks[1].state, blocks[1].start_tick, blocks[1].end_tick) == ("off", 2, 3)
    assert blocks[1].fraction_off_at_start == 1.0
    assert (blocks[2].state, blocks[2].start_tick, blocks[2].end_tick) == ("on", 4, 4)


def test_minority_off_stays_on_by_majority_rule():
    cell_ids = frozenset({"c1", "c2", "c3"})
    ticks = [_tick(0, [_off("c1"), _on("c2"), _on("c3")])]  # 1/3 off, not a majority
    blocks = group_schedule_blocks(ticks, cell_ids)
    assert len(blocks) == 1
    assert blocks[0].state == "on"
    assert blocks[0].fraction_off_at_start == 1 / 3


def test_only_cells_in_group_count_towards_fraction():
    cell_ids = frozenset({"c1", "c2"})
    ticks = [_tick(0, [_off("c1"), _off("c99")])]  # c99 is not in this group
    blocks = group_schedule_blocks(ticks, cell_ids)
    assert blocks[0].fraction_off_at_start == 0.5
    assert blocks[0].state == "on"  # 0.5 is not > 0.5


def test_block_times_come_from_tick_timestamps():
    ticks = [_tick(t, [_on("c1")]) for t in range(3)]
    blocks = group_schedule_blocks(ticks, frozenset({"c1"}))
    assert blocks[0].start_time == START
    assert blocks[0].end_time == START + timedelta(minutes=30)


def test_majority_reduced_is_reduced_not_on_or_off():
    cell_ids = frozenset({"c1", "c2"})
    ticks = [_tick(0, [_reduced("c1"), _reduced("c2")])]
    blocks = group_schedule_blocks(ticks, cell_ids)
    assert blocks[0].state == "reduced"


def test_mixed_off_and_reduced_majority_is_off_not_reduced():
    # majority fully off (not just impacted) -> "off" takes priority over "reduced".
    cell_ids = frozenset({"c1", "c2", "c3"})
    ticks = [_tick(0, [_off("c1"), _off("c2"), _reduced("c3")])]
    blocks = group_schedule_blocks(ticks, cell_ids)
    assert blocks[0].state == "off"


def test_lumen_milp_style_ticks_with_empty_forced_off_list_still_derive_off():
    # Regression (Opus review HIGH #6): lumen_milp never populates forced_off_cell_ids -- state
    # must come from the real served/shed rows regardless.
    cell_ids = frozenset({"c1", "c2"})
    ticks = [_tick(0, [_off("c1"), _off("c2")], forced_off=[])]
    blocks = group_schedule_blocks(ticks, cell_ids)
    assert blocks[0].state == "off"


def test_tier_exempt_style_partial_tier_service_is_reduced_not_off():
    # Regression (Opus review HIGH #6): a tier_exempt cell with T0/T0-D/T1 still served but T3/T4
    # shed is genuinely "reduced", not fully dark -- multiple CellTierRecord rows for the same cell
    # (one per tier) must be summed before classifying.
    cell_ids = frozenset({"c1"})
    exempt_cell_rows = [
        _row("c1", served_kw=20.0, shed_kw=0.0, tier="T0"),  # essential tier stays served
        _row("c1", served_kw=0.0, shed_kw=10.0, tier="T3"),  # comfort tier cut
    ]
    ticks = [_tick(0, exempt_cell_rows, forced_off=["c1"])]  # controller would report this as "off"
    blocks = group_schedule_blocks(ticks, cell_ids)
    assert blocks[0].state == "reduced"  # not "off" -- T0 is still genuinely served
