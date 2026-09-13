"""Powerflow validation on a hand-built 3-bus toy feeder (S4 brief, powerflow deliverable)."""

from __future__ import annotations

import pandapower as pp

from lumen_sim.powerflow.validate import PowerflowCache, validate_dispatch

LV_KV = 0.4
LIGHT_LINE_TYPE = "NAYY 4x120 SE"
THIN_LINE_TYPE = "NAYY 4x50 SE"


def _radial_lv_net(line_type: str, line_length_km: float) -> pp.pandapowerNet:
    """slack(bus0) --line-- bus1(cell-a) --line-- bus2(cell-b), all at 0.4 kV."""
    net = pp.create_empty_network()
    b0 = pp.create_bus(net, vn_kv=LV_KV, name="slack")
    b1 = pp.create_bus(net, vn_kv=LV_KV, name="cell-a")
    b2 = pp.create_bus(net, vn_kv=LV_KV, name="cell-b")
    pp.create_ext_grid(net, bus=b0, vm_pu=1.0)
    pp.create_line(net, from_bus=b0, to_bus=b1, length_km=line_length_km, std_type=line_type,
                    name="line-slack-a")
    pp.create_line(net, from_bus=b1, to_bus=b2, length_km=line_length_km, std_type=line_type,
                    name="line-a-b")
    return net


def test_light_load_converges_near_nominal_voltage_with_no_violations():
    net = _radial_lv_net(LIGHT_LINE_TYPE, line_length_km=0.1)
    bus_by_cell = {"cell-a": 1, "cell-b": 2}
    result = validate_dispatch(net, bus_by_cell, cell_loads_kw={"cell-a": 5.0, "cell-b": 5.0},
                                asset_injections_kw={})
    assert result.converged
    assert result.violations == []
    for cell_id, vm_pu in result.bus_voltages_pu.items():
        assert 0.98 <= vm_pu <= 1.02, (cell_id, vm_pu)


def _mixed_lines_net() -> pp.pandapowerNet:
    """slack -[light, short]- cell-a -[thin, longer]- cell-b, so only the a-b leg is stress-tested."""
    net = pp.create_empty_network()
    b0 = pp.create_bus(net, vn_kv=LV_KV, name="slack")
    b1 = pp.create_bus(net, vn_kv=LV_KV, name="cell-a")
    b2 = pp.create_bus(net, vn_kv=LV_KV, name="cell-b")
    pp.create_ext_grid(net, bus=b0, vm_pu=1.0)
    pp.create_line(net, from_bus=b0, to_bus=b1, length_km=0.1, std_type=LIGHT_LINE_TYPE,
                    name="line-slack-a")
    pp.create_line(net, from_bus=b1, to_bus=b2, length_km=0.5, std_type=THIN_LINE_TYPE,
                    name="line-a-b")
    return net


def test_heavy_load_on_thin_long_line_overloads_it():
    net = _mixed_lines_net()
    bus_by_cell = {"cell-a": 1, "cell-b": 2}
    result = validate_dispatch(net, bus_by_cell, cell_loads_kw={"cell-a": 0.0, "cell-b": 110.0},
                                asset_injections_kw={})
    assert result.converged
    overloaded = [v for v in result.violations if "line-a-b" in v and "%" in v]
    assert overloaded, result.violations
    assert result.line_loadings_pct["line-a-b"] > 100.0


def test_der_injection_relieves_downstream_voltage():
    net = _mixed_lines_net()
    bus_by_cell = {"cell-a": 1, "cell-b": 2}
    unserved = validate_dispatch(net, bus_by_cell, cell_loads_kw={"cell-a": 0.0, "cell-b": 70.0},
                                  asset_injections_kw={})
    served_by_genset = validate_dispatch(net, bus_by_cell, cell_loads_kw={"cell-a": 0.0, "cell-b": 70.0},
                                          asset_injections_kw={"genset-b": ("cell-b", 50.0)})
    assert served_by_genset.bus_voltages_pu["cell-b"] > unserved.bus_voltages_pu["cell-b"]


def test_isolated_bus_is_flagged_but_solve_still_reported_converged():
    """pandapower's default connectivity check does not raise for an unreachable bus; it reports
    NaN for that bus's voltage. `validate_dispatch` must surface that as a violation, not silently
    drop the cell or crash on the NaN."""
    net = pp.create_empty_network()
    b0 = pp.create_bus(net, vn_kv=LV_KV, name="slack")
    b1 = pp.create_bus(net, vn_kv=LV_KV, name="isolated")
    pp.create_ext_grid(net, bus=b0, vm_pu=1.0)
    result = validate_dispatch(net, {"isolated-cell": b1}, cell_loads_kw={"isolated-cell": 10.0},
                                asset_injections_kw={})
    assert result.converged is True
    assert "isolated-cell" not in result.bus_voltages_pu
    assert any("isolated-cell" in v and "isolated" in v for v in result.violations)


def test_genuine_loadflow_failure_is_reported_not_raised(monkeypatch):
    net = _radial_lv_net(LIGHT_LINE_TYPE, line_length_km=0.1)

    def _raise(*args, **kwargs):
        raise pp.LoadflowNotConverged("did not converge")

    monkeypatch.setattr(pp, "runpp", _raise)
    result = validate_dispatch(net, {"cell-a": 1, "cell-b": 2}, {"cell-a": 5.0}, {})
    assert result.converged is False
    assert result.bus_voltages_pu == {}
    assert result.line_loadings_pct == {}
    assert any("not converge" in v.lower() for v in result.violations)


def test_cache_returns_same_result_without_recomputing(monkeypatch):
    net = _radial_lv_net(LIGHT_LINE_TYPE, line_length_km=0.1)
    bus_by_cell = {"cell-a": 1, "cell-b": 2}
    cache = PowerflowCache()
    calls = {"n": 0}

    def build():
        calls["n"] += 1
        return validate_dispatch(net, bus_by_cell, {"cell-a": 5.0, "cell-b": 5.0}, {})

    first = cache.get_or_compute("run-1", 0, build)
    second = cache.get_or_compute("run-1", 0, build)
    assert first is second
    assert calls["n"] == 1

    third = cache.get_or_compute("run-1", 1, build)
    assert third is not first
    assert calls["n"] == 2
