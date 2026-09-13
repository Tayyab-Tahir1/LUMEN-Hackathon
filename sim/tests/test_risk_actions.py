"""Readiness actions per risk state, with autonomy levels (docs/PLAN.md §6.3, §6.10)."""

from __future__ import annotations

from lumen_sim.risk.actions import ACTIONS, actions_for_state
from lumen_sim.risk.state_machine import RiskState


def test_no_action_ever_reaches_l3():
    """L3 (breakers, T0/T0-D changes) is 'never' per PLAN §6.10 -- readiness actions must never
    claim that autonomy level."""
    assert all(a.autonomy != "L3" for a in ACTIONS)


def test_normal_state_proposes_nothing():
    assert actions_for_state(RiskState.normal) == ()


def test_precharge_ev_fleet_is_l2_and_only_at_readiness_or_emergency():
    precharge = next(a for a in ACTIONS if a.id == "precharge_ev_fleet")
    assert precharge.autonomy == "L2"
    assert RiskState.readiness in precharge.states
    assert RiskState.emergency in precharge.states
    assert RiskState.watch not in precharge.states
    assert RiskState.normal not in precharge.states


def test_confirm_genset_fuel_is_recommend_only():
    confirm = next(a for a in ACTIONS if a.id == "confirm_genset_fuel")
    assert confirm.autonomy == "L1"


def test_actions_for_readiness_includes_precharge_and_precompute_shedding():
    ids = {a.id for a in actions_for_state(RiskState.readiness)}
    assert "precharge_ev_fleet" in ids
    assert "precompute_shedding_schedule" in ids


def test_actions_for_watch_includes_active_prevention_levers():
    ids = {a.id for a in actions_for_state(RiskState.watch)}
    assert "defer_ev_charging" in ids
    assert "preheat_buildings" in ids


def test_every_action_id_is_unique():
    ids = [a.id for a in ACTIONS]
    assert len(ids) == len(set(ids))


def test_actions_for_state_only_returns_actions_listing_that_state():
    for state in RiskState:
        for action in actions_for_state(state):
            assert state in action.states
