"""Provider adapter: MockProvider mechanics and OpenAIProvider's guarded construction. Never
touches the network -- `OpenAIProvider` is only ever constructed here to prove it refuses cleanly
when there's no key, not to make a real call."""

from __future__ import annotations

import os

import pytest

from lumen_sim.agent.llm import (
    AssistantTurn,
    Message,
    MockProvider,
    OpenAIProvider,
    ProviderResult,
    ProviderUnavailable,
    ToolCall,
    price_usd,
    scripted_text,
    scripted_tool_call,
)


def test_mock_provider_pops_scripted_responses_in_order():
    provider = MockProvider(responses=[scripted_text("first"), scripted_text("second")])

    first = provider.chat([Message("user", "hi")], [], model="gpt-5.6-luna")
    second = provider.chat([Message("user", "again")], [], model="gpt-5.6-luna")

    assert first.turn.content == "first"
    assert second.turn.content == "second"
    assert len(provider.calls) == 2


def test_mock_provider_raises_when_script_is_exhausted():
    provider = MockProvider(responses=[scripted_text("only one")])
    provider.chat([Message("user", "hi")], [], model="gpt-5.6-luna")

    with pytest.raises(AssertionError):
        provider.chat([Message("user", "hi")], [], model="gpt-5.6-luna")


def test_scripted_tool_call_carries_zero_cost_by_default():
    provider = MockProvider(responses=[scripted_tool_call("get_state", {"run_id": "r1"})])

    result = provider.chat([Message("user", "hi")], [], model="gpt-5.6-luna")

    assert result.turn.tool_calls == (ToolCall("call_get_state", "get_state", {"run_id": "r1"}),)
    assert result.cost_usd == pytest.approx(0.0)


def test_scripted_tool_call_can_simulate_a_nonzero_cost_for_budget_tests():
    provider = MockProvider(responses=[scripted_tool_call("get_state", {}, cost_usd=1.5)])

    result = provider.chat([Message("user", "hi")], [], model="gpt-5.6-terra")

    assert result.cost_usd == pytest.approx(1.5, abs=0.01)


def test_price_usd_uses_the_verified_pricing_table():
    cost = price_usd("gpt-5.6-luna", input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost == pytest.approx(0.20 + 1.20)


def test_price_usd_charges_the_high_unknown_rate_rather_than_zero():
    """docs/briefs/S6-agent-fixes.md #1: $0.0 for an unrecognised model let the budget cap never
    trip at all -- it must fail closed instead."""
    cost = price_usd("some-future-model", 1_000_000, 1_000_000)
    assert cost > price_usd("gpt-5.6-terra", 1_000_000, 1_000_000)


def test_price_usd_prices_a_resolved_snapshot_id_like_its_alias():
    """The real API returns a dated snapshot id (e.g. `gpt-5.6-luna-2026-07-30`), not the bare
    alias requested -- it must still match `MODEL_PRICING` by prefix, not fall through to the
    unknown-model rate."""
    aliased = price_usd("gpt-5.6-luna", 500_000, 500_000)
    snapshot = price_usd("gpt-5.6-luna-2026-07-30", 500_000, 500_000)
    assert snapshot == pytest.approx(aliased)
    assert snapshot != pytest.approx(price_usd("gpt-5.6-terra", 500_000, 500_000))


def test_openai_provider_refuses_cleanly_with_no_key():
    env = dict(os.environ)
    os.environ.pop("OPENAI_API_KEY", None)
    try:
        with pytest.raises(ProviderUnavailable):
            OpenAIProvider(api_key=None)
    finally:
        os.environ.clear()
        os.environ.update(env)


def test_provider_result_computes_cost_from_tokens():
    result = ProviderResult(
        turn=AssistantTurn(content="hi"), model="gpt-5.6-terra", input_tokens=500_000, output_tokens=100_000,
    )
    assert result.cost_usd == pytest.approx(2.00 * 0.5 + 12.00 * 0.1)


def test_blank_env_knobs_fall_back_to_defaults(monkeypatch):
    # docker compose passes an unset .env knob through as "" (S9 addendum): blank must mean default,
    # not an empty model id or a float("") crash.
    from lumen_sim.agent import cache, llm

    monkeypatch.setenv("LUMEN_MODEL_FAST", "")
    monkeypatch.setenv("LUMEN_MODEL_STRONG", "")
    monkeypatch.setenv("LUMEN_AGENT_BUDGET_USD", "")
    assert llm.fast_model() == llm.DEFAULT_FAST_MODEL
    assert llm.strong_model() == llm.DEFAULT_STRONG_MODEL
    assert cache.budget_cap_usd() == cache.DEFAULT_BUDGET_USD
    monkeypatch.setenv("LUMEN_MODEL_FAST", "gpt-5.6-luna")
    monkeypatch.setenv("LUMEN_AGENT_BUDGET_USD", "3.5")
    assert llm.fast_model() == "gpt-5.6-luna"
    assert cache.budget_cap_usd() == 3.5
