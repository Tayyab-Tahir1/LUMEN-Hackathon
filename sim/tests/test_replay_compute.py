"""Pure replay-computation logic (S8 "Replays", docs/API.md): `assemble_replay`'s deltas
arithmetic against synthetic controller results (fast, no engine run), plus one real end-to-end
`compute_replay` against the shortest case-library preset to confirm the actual shape matches
docs/API.md.

Bug-fix regression coverage (Lumen supervisor fable, from the real `tallinn_coldsnap` cached
replay): `eur_vs_diesel` mislabelled a VoLL-dominated figure as a diesel comparison, `co2_kg` could
legitimately go negative with no explanation, and `people_hours_sheltered` was always 0.

Bug-fix regression coverage (Opus review HIGH #4, Lumen supervisor fable decision): the old
combined `unserved_value_eur` priced comfort-tier shedding at the same full VoLL as essential-tier
shedding, which made a deliberate, minor comfort-for-essential MILP trade-off (`valencia_blackout`)
read as a net loss. See `test_deltas_pin_hand_computed_toy_case_with_comfort_split` for the pinned
essential/comfort-split formulas."""

from __future__ import annotations

from lumen_sim.api.replay_compute import ASSUMPTIONS, assemble_replay, compute_replay, run_replay_controller
from lumen_sim.domain import Tier
from lumen_sim.kpi.metrics import COMFORT_VOLL_FRACTION, VOLL_EUR_PER_KWH_BY_TIER
from lumen_sim.scenarios.library import PRESETS


def _controller_result(
    controller_name: str, *, fuel_cost_eur: float, unserved_essential_value_eur: float,
    unserved_comfort_value_eur: float, diesel_co2_kg: float, people_hours_sheltered: float,
    ev_owner_earnings_eur: float, survival_t0d: float, essential_shed_t1: float, comfort_shed_t1: float,
) -> dict:
    return {
        "controller_name": controller_name,
        "kpis": {
            "survival_hours_by_tier": {"T0D": survival_t0d, "T1": 10.0},
            "essential_served_kwh_by_tier": {"T0D": 0.0, "T1": 0.0},
            "essential_shed_kwh_by_tier": {"T0D": 0.0, "T1": essential_shed_t1},
            "comfort_served_kwh_by_tier": {"T0D": 0.0, "T1": 0.0},
            "comfort_shed_kwh_by_tier": {"T0D": 0.0, "T1": comfort_shed_t1},
            "people_hours_sheltered": people_hours_sheltered,
            "fuel_cost_eur": fuel_cost_eur,
            "unserved_essential_value_eur": unserved_essential_value_eur,
            "unserved_comfort_value_eur": unserved_comfort_value_eur,
            "unserved_comfort_value_eur_sensitivity": {
                "0.05": unserved_comfort_value_eur * 0.5,
                "0.1": unserved_comfort_value_eur,
                "0.25": unserved_comfort_value_eur * 2.5,
            },
            "unserved_value_eur": unserved_essential_value_eur + unserved_comfort_value_eur,
            "cost_eur": fuel_cost_eur + unserved_essential_value_eur + unserved_comfort_value_eur,
            "ev_owner_earnings_eur": ev_owner_earnings_eur,
            "diesel_co2_kg": diesel_co2_kg,
        },
        "series": [],
    }


def test_assemble_replay_deltas_sign_convention():
    preset = PRESETS["tallinn_coldsnap"]
    as_happened = _controller_result(
        preset.current_practice_baseline, fuel_cost_eur=1_000.0, unserved_essential_value_eur=19_000.0,
        unserved_comfort_value_eur=0.0, diesel_co2_kg=5_000.0, people_hours_sheltered=1_000.0,
        ev_owner_earnings_eur=0.0, survival_t0d=40.0, essential_shed_t1=500.0, comfort_shed_t1=200.0,
    )
    with_lumen = _controller_result(
        "lumen_milp", fuel_cost_eur=1_500.0, unserved_essential_value_eur=3_500.0,
        unserved_comfort_value_eur=0.0, diesel_co2_kg=3_000.0, people_hours_sheltered=1_800.0,
        ev_owner_earnings_eur=90.0, survival_t0d=60.0, essential_shed_t1=100.0, comfort_shed_t1=50.0,
    )

    replay = assemble_replay(preset, as_happened, with_lumen)

    assert replay["preset_id"] == preset.id
    assert replay["narrative"]["current_practice_baseline"] == preset.current_practice_baseline
    assert replay["assumptions"] is ASSUMPTIONS
    deltas = replay["deltas"]
    # survival_hours_by_tier and people_hours_sheltered: with_lumen - as_happened.
    assert deltas["survival_hours_by_tier"]["T0D"] == 20.0
    assert deltas["survival_hours_by_tier"]["T1"] == 0.0
    assert deltas["people_hours_sheltered"] == 800.0
    # unserved_kwh/avoided_unserved_value_eur/fuel_cost_eur/co2_kg: as_happened - with_lumen.
    assert deltas["unserved_kwh"] == (500.0 + 200.0) - (100.0 + 50.0)
    assert deltas["unserved_essential_kwh"] == 500.0 - 100.0
    assert deltas["unserved_comfort_kwh"] == 200.0 - 50.0
    assert deltas["avoided_unserved_value_eur"] == 19_000.0 - 3_500.0
    assert deltas["unserved_essential_value_eur"] == 19_000.0 - 3_500.0
    assert deltas["unserved_comfort_value_eur"] == 0.0
    assert deltas["fuel_cost_eur"] == 1_000.0 - 1_500.0  # Lumen burned more fuel here -- negative
    assert deltas["co2_kg"] == 2_000.0
    # ev_compensation_eur is with_lumen's own earnings, not a delta.
    assert deltas["ev_compensation_eur"] == 90.0
    assert deltas["dispatch_differs"] is True
    # co2_kg positive here (Lumen emits less) -- no caveat needed.
    assert replay["narrative"]["co2_caveat"] is None
    assert replay["narrative"]["fuel_cost_caveat"] is not None  # Lumen's fuel cost is higher here
    assert replay["narrative"]["unserved_essential_value_caveat"] is None


def test_assemble_replay_deltas_can_be_negative_if_lumen_is_worse():
    preset = PRESETS["lviv_strike"]
    as_happened = _controller_result(
        preset.current_practice_baseline, fuel_cost_eur=500.0, unserved_essential_value_eur=9_500.0,
        unserved_comfort_value_eur=0.0, diesel_co2_kg=1_000.0, people_hours_sheltered=500.0,
        ev_owner_earnings_eur=0.0, survival_t0d=50.0, essential_shed_t1=100.0, comfort_shed_t1=0.0,
    )
    with_lumen = _controller_result(
        "lumen_milp", fuel_cost_eur=700.0, unserved_essential_value_eur=11_300.0,
        unserved_comfort_value_eur=0.0, diesel_co2_kg=1_500.0, people_hours_sheltered=400.0,
        ev_owner_earnings_eur=15.0, survival_t0d=30.0, essential_shed_t1=200.0, comfort_shed_t1=0.0,
    )
    replay = assemble_replay(preset, as_happened, with_lumen)
    deltas = replay["deltas"]
    assert deltas["survival_hours_by_tier"]["T0D"] == -20.0
    assert deltas["avoided_unserved_value_eur"] == -1_800.0
    assert deltas["unserved_essential_value_eur"] == -1_800.0
    assert deltas["fuel_cost_eur"] == -200.0
    assert deltas["co2_kg"] == -500.0
    # Lumen is worse here: essential-value caveat must fire, explaining a possible MILP trade-off.
    assert replay["narrative"]["unserved_essential_value_caveat"] is not None
    assert replay["narrative"]["fuel_cost_caveat"] is not None


def test_co2_caveat_populated_only_when_lumen_emits_more():
    preset = PRESETS["lviv_strike"]
    worse = _controller_result(
        preset.current_practice_baseline, fuel_cost_eur=0.0, unserved_essential_value_eur=0.0,
        unserved_comfort_value_eur=0.0, diesel_co2_kg=1_000.0, people_hours_sheltered=0.0,
        ev_owner_earnings_eur=0.0, survival_t0d=0.0, essential_shed_t1=0.0, comfort_shed_t1=0.0,
    )
    better = _controller_result(
        "lumen_milp", fuel_cost_eur=0.0, unserved_essential_value_eur=0.0,
        unserved_comfort_value_eur=0.0, diesel_co2_kg=1_500.0, people_hours_sheltered=0.0,
        ev_owner_earnings_eur=0.0, survival_t0d=0.0, essential_shed_t1=0.0, comfort_shed_t1=0.0,
    )
    replay = assemble_replay(preset, worse, better)
    assert replay["deltas"]["co2_kg"] < 0
    assert replay["narrative"]["co2_caveat"] is not None
    assert "co2_intensity_kg_per_mwh_served" in replay["narrative"]["co2_caveat"]


def test_deltas_pin_hand_computed_toy_case():
    """Hand-computed against the real formulas (kpi.metrics.fuel_cost_eur/unserved_essential_value_eur,
    VOLL_EUR_PER_KWH_BY_TIER), not just re-stating whatever the code returns."""
    preset = PRESETS["aging_cable"]
    voll_t1 = VOLL_EUR_PER_KWH_BY_TIER[Tier.T1]  # 10.0 EUR/kWh
    as_happened = _controller_result(
        preset.current_practice_baseline,
        fuel_cost_eur=0.0, unserved_essential_value_eur=100.0 * voll_t1,  # 100 kWh shed at T1
        unserved_comfort_value_eur=0.0,
        diesel_co2_kg=0.0, people_hours_sheltered=0.0, ev_owner_earnings_eur=0.0,
        survival_t0d=24.0, essential_shed_t1=100.0, comfort_shed_t1=0.0,
    )
    with_lumen = _controller_result(
        "lumen_milp",
        fuel_cost_eur=50.0, unserved_essential_value_eur=20.0 * voll_t1,  # 20 kWh shed at T1 instead
        unserved_comfort_value_eur=0.0,
        diesel_co2_kg=140.0, people_hours_sheltered=0.0, ev_owner_earnings_eur=6.0,
        survival_t0d=24.0, essential_shed_t1=20.0, comfort_shed_t1=0.0,
    )
    deltas = assemble_replay(preset, as_happened, with_lumen)["deltas"]
    assert deltas["unserved_kwh"] == 80.0  # 100 - 20 kWh
    assert deltas["unserved_essential_kwh"] == 80.0
    assert deltas["unserved_comfort_kwh"] == 0.0
    assert deltas["avoided_unserved_value_eur"] == 800.0  # 80 kWh * 10 EUR/kWh VoLL
    assert deltas["unserved_essential_value_eur"] == 800.0
    assert deltas["fuel_cost_eur"] == -50.0  # Lumen alone spent on diesel here
    assert deltas["ev_compensation_eur"] == 6.0
    assert deltas["co2_kg"] == -140.0  # Lumen alone burned diesel here


def test_deltas_pin_hand_computed_toy_case_with_comfort_split():
    """Comfort-tier shedding priced at VoLL x COMFORT_VOLL_FRACTION, independently of the essential
    term -- the exact split that made valencia_blackout's minor comfort-for-essential trade-off no
    longer read as a net loss (Opus review HIGH #4)."""
    preset = PRESETS["aging_cable"]
    voll_t1 = VOLL_EUR_PER_KWH_BY_TIER[Tier.T1]  # 10.0 EUR/kWh
    # as_happened: 0 essential shed, 50 kWh comfort shed at T1.
    # with_lumen: 10 kWh essential shed (trades a little essential for zero comfort shedding).
    as_happened = _controller_result(
        preset.current_practice_baseline,
        fuel_cost_eur=0.0, unserved_essential_value_eur=0.0,
        unserved_comfort_value_eur=50.0 * voll_t1 * COMFORT_VOLL_FRACTION,
        diesel_co2_kg=0.0, people_hours_sheltered=0.0, ev_owner_earnings_eur=0.0,
        survival_t0d=24.0, essential_shed_t1=0.0, comfort_shed_t1=50.0,
    )
    with_lumen = _controller_result(
        "lumen_milp",
        fuel_cost_eur=0.0, unserved_essential_value_eur=10.0 * voll_t1,
        unserved_comfort_value_eur=0.0,
        diesel_co2_kg=0.0, people_hours_sheltered=0.0, ev_owner_earnings_eur=0.0,
        survival_t0d=24.0, essential_shed_t1=10.0, comfort_shed_t1=0.0,
    )
    deltas = assemble_replay(preset, as_happened, with_lumen)["deltas"]
    # Lumen sheds MORE essential (worse by essential-value alone) but sheds LESS comfort overall.
    assert deltas["unserved_essential_kwh"] == -10.0
    assert deltas["unserved_essential_value_eur"] == -100.0  # -10 kWh * 10 EUR/kWh
    assert deltas["unserved_comfort_kwh"] == 50.0
    assert deltas["unserved_comfort_value_eur"] == 50.0 * voll_t1 * COMFORT_VOLL_FRACTION
    # Comfort priced at 10% of essential VoLL -- 10 kWh essential (-100 EUR) still outweighs 50 kWh
    # comfort (+50 EUR) at the default fraction, unlike the old combined KPI which priced both at
    # full VoLL (50 kWh comfort at full VoLL would have outweighed 10 kWh essential, masking the
    # essential-tier regression entirely).
    assert deltas["avoided_unserved_value_eur"] == (
        deltas["unserved_essential_value_eur"] + deltas["unserved_comfort_value_eur"]
    )
    assert deltas["avoided_unserved_value_eur"] < 0  # essential regression dominates at the default fraction


def test_chp_loss_preset_is_flagged_as_a_proxy_for_tallinn_coldsnap():
    # Bug fix regression (S8, Opus review MEDIUM #10): chp_loss runs the exact same scenario as
    # tallinn_coldsnap (no CHP asset exists in the domain model yet) -- must be flagged, not left
    # for a viewer to discover the two presets are byte-identical on their own.
    assert PRESETS["chp_loss"].proxy is True
    assert PRESETS["tallinn_coldsnap"].proxy is False
    fake = _controller_result(
        "x", fuel_cost_eur=0.0, unserved_essential_value_eur=0.0, unserved_comfort_value_eur=0.0,
        diesel_co2_kg=0.0, people_hours_sheltered=0.0, ev_owner_earnings_eur=0.0, survival_t0d=0.0,
        essential_shed_t1=0.0, comfort_shed_t1=0.0,
    )
    replay = assemble_replay(PRESETS["chp_loss"], fake, fake)
    assert replay["narrative"]["proxy"] is True


def test_run_replay_controller_real_engine_run_matches_documented_shape():
    # The shortest preset (12h * 4 ticks/h = 48 ticks) -- real engine run, not mocked, to confirm
    # `run_replay_controller`'s series/kpis shape actually matches docs/API.md "Replays".
    preset = PRESETS["cyber_scada"]
    result = run_replay_controller(preset, preset.current_practice_baseline)

    assert result["controller_name"] == preset.current_practice_baseline
    assert isinstance(result["kpis"], dict)
    for key in (
        "survival_hours_by_tier", "fuel_cost_eur", "unserved_value_eur",
        "unserved_essential_value_eur", "unserved_comfort_value_eur",
        "unserved_comfort_value_eur_sensitivity",
        "co2_intensity_kg_per_mwh_served", "people_hours_sheltered",
    ):
        assert key in result["kpis"]
    assert len(result["series"]) == 48
    first = result["series"][0]
    assert set(first) == {
        "tick", "timestamp", "essential_served_kw", "essential_shed_kw",
        "comfort_served_kw", "comfort_shed_kw", "grid_import_kw", "risk_state",
    }
    assert first["tick"] == 0
    assert isinstance(first["timestamp"], str)


def test_compute_replay_end_to_end_for_shortest_preset():
    payload = compute_replay("cyber_scada")
    assert payload["preset_id"] == "cyber_scada"
    assert payload["as_happened"]["controller_name"] == "tallinn_line_rotation"
    assert payload["with_lumen"]["controller_name"] == "lumen_milp"
    assert set(payload["deltas"]) == {
        "survival_hours_by_tier", "unserved_kwh", "unserved_essential_kwh", "unserved_comfort_kwh",
        "people_hours_sheltered", "avoided_unserved_value_eur", "unserved_essential_value_eur",
        "unserved_comfort_value_eur", "unserved_comfort_value_eur_sensitivity", "fuel_cost_eur",
        "ev_compensation_eur", "co2_kg", "dispatch_differs",
    }
    assert "assumptions" in payload
    assert "co2_caveat" in payload["narrative"]
    # cyber_scada: CyberDegradedController substitutes the same rule-based stack for both arms
    # once the cyber precursor crosses Warning severity -- dispatch is expected to be identical.
    assert payload["deltas"]["dispatch_differs"] is False
    assert payload["narrative"]["dispatch_note"] is not None
    assert payload["narrative"]["demo"] is True
    assert payload["narrative"]["limitation"] is None
