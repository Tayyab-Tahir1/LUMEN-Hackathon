"""Provider adapter: one tool-calling chat interface (docs/PLAN.md §6.10, docs/briefs/S6-lumen-agent.md).

We own the agent loop -- not the OpenAI Agents SDK -- so every tool call, approval and rejection
passes through `agent.runtime.AgentRuntime` and lands in the audit log (EU AI Act Annex III(2)
logging/interruptibility requirement). `Provider` is the one seam a real model call crosses:
`OpenAIProvider` (Responses API, function calling) for real runs, `MockProvider` (deterministic,
scripted) for pytest and for any run with no `OPENAI_API_KEY` -- pytest must never import `openai`
successfully touch the network, so `OpenAIProvider`'s `import openai` is guarded and raises a clear
`ProviderUnavailable` at construction time, not at import time, if the package is missing.

Model ids come from env (`LUMEN_MODEL_FAST` / `LUMEN_MODEL_STRONG`) with defaults verified against
the account's live `client.models.list()` on 2026-09-23, the day after the GPT-6 launch --
`gpt-6-luna` and `gpt-6-sol`; see docs/AGENT.md for the verification note and the pricing
source. Prices are looked up from `MODEL_PRICING`, never inlined at a call site, so a price change
is a one-line edit -- `MODEL_PRICING` itself is marked with the date/source it was last checked and
must be re-verified before relying on it for a real budget.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

DEFAULT_FAST_MODEL = "gpt-6-luna"
DEFAULT_STRONG_MODEL = "gpt-6-sol"

# $ per 1,000,000 tokens (input, output). GPT-6 rows verified 2026-09-23 against
# developers.openai.com/api/docs/pricing (Standard tier); the GPT-5.6 rows stay so anyone pinning
# the old ids via env is still priced correctly. Re-verify before a real budget run; do not inline
# these numbers anywhere else.
MODEL_PRICING: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6-sol": (2.00, 10.00),
    "gpt-6-astra": (10.00, 50.00),
    "gpt-5.6-luna": (0.20, 1.20),
    "gpt-5.6-terra": (2.00, 12.00),
}

# Deliberately high (well above Sol's own rate): a model id that matches nothing in
# `MODEL_PRICING`, exactly or by prefix, must fail the budget cap CLOSED -- charged as if it were
# expensive -- rather than silently costing $0.0 forever (docs/briefs/S6-agent-fixes.md #1: this was
# the first critical bug, `response.model` returning a dated snapshot id like
# `gpt-5.6-luna-2026-07-30` that never matched the bare alias key at all).
UNKNOWN_MODEL_RATE: tuple[float, float] = (10.00, 30.00)


def fast_model() -> str:
    # `or`, not a default arg: docker compose passes an unset .env knob through as "" (S9 addendum).
    return os.environ.get("LUMEN_MODEL_FAST") or DEFAULT_FAST_MODEL


def strong_model() -> str:
    return os.environ.get("LUMEN_MODEL_STRONG") or DEFAULT_STRONG_MODEL


def _pricing_for(model: str) -> tuple[float, float]:
    if model in MODEL_PRICING:
        return MODEL_PRICING[model]
    # Prefix match: a resolved snapshot id (e.g. "gpt-5.6-luna-2026-07-30") still starts with its
    # alias ("gpt-5.6-luna"). Longest known key first so a more specific alias always wins.
    for known in sorted(MODEL_PRICING, key=len, reverse=True):
        if model.startswith(known):
            return MODEL_PRICING[known]
    return UNKNOWN_MODEL_RATE


def price_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Prefix-matches `model` against `MODEL_PRICING` and falls back to the deliberately-high
    `UNKNOWN_MODEL_RATE` for anything that matches nothing at all -- never `0.0` -- so a renamed or
    resolved-snapshot model id fails the budget cap closed instead of costing nothing forever."""
    input_rate, output_rate = _pricing_for(model)
    return (input_tokens / 1_000_000) * input_rate + (output_tokens / 1_000_000) * output_rate


Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema, `strict` structured-output compatible


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_call_id: str | None = None  # set on role="tool": which call this is the result of
    name: str | None = None  # set on role="tool": the tool name, for providers that want it
    tool_calls: tuple[ToolCall, ...] = ()  # set on role="assistant": what it called this turn


@dataclass(frozen=True)
class AssistantTurn:
    content: str | None
    tool_calls: tuple[ToolCall, ...] = ()


@dataclass(frozen=True)
class ProviderResult:
    turn: AssistantTurn
    model: str
    input_tokens: int
    output_tokens: int

    @property
    def cost_usd(self) -> float:
        return price_usd(self.model, self.input_tokens, self.output_tokens)


class Provider(Protocol):
    def chat(
        self, messages: Iterable[Message], tools: Iterable[ToolSpec], model: str
    ) -> ProviderResult: ...


class ProviderUnavailable(RuntimeError):
    """Raised at `OpenAIProvider()` construction, not at import time, so a process that never
    builds one (every pytest run, any process with no key) never needs `openai` installed."""


class OpenAIProvider:
    """Real provider: Responses API, function calling with strict structured outputs
    (docs/PLAN.md §6.10). `OPENAI_API_KEY` is read from the environment only (a git-ignored `.env`
    loads it before this constructs) -- never logged, never written anywhere in this repo."""

    def __init__(self, api_key: str | None = None) -> None:
        try:
            import openai
        except ImportError as exc:
            raise ProviderUnavailable(
                "the `openai` package is not installed -- MockProvider is available without it; "
                "installing openai requires operator approval (docs/briefs/S6-lumen-agent.md)"
            ) from exc
        key = api_key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ProviderUnavailable("OPENAI_API_KEY is not set in the environment")
        self._client = openai.OpenAI(api_key=key)

    def chat(
        self, messages: Iterable[Message], tools: Iterable[ToolSpec], model: str
    ) -> ProviderResult:
        instructions, input_items = _to_responses_input(messages)
        tool_params = [
            {
                "type": "function",
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
                "strict": True,
            }
            for t in tools
        ]
        response = self._client.responses.create(
            model=model,
            instructions=instructions,
            input=input_items,
            tools=tool_params,
            tool_choice="auto" if tool_params else "none",
        )
        turn = _from_responses_output(response.output)
        usage = response.usage
        return ProviderResult(
            turn=turn, model=response.model,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
        )


def _to_responses_input(messages: Iterable[Message]) -> tuple[str | None, list[dict[str, Any]]]:
    """Splits out the (single, optional) leading system message as `instructions` -- the Responses
    API's dedicated slot for it -- and turns the rest into `input` items, threading prior tool calls
    back in as `function_call`/`function_call_output` pairs so a stateless `responses.create` call
    still sees the whole running conversation (we own the loop; no `previous_response_id` chaining)."""
    instructions: str | None = None
    items: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "system" and instructions is None:
            instructions = m.content
            continue
        if m.role == "tool":
            items.append({
                "type": "function_call_output", "call_id": m.tool_call_id, "output": m.content,
            })
            continue
        if m.role == "assistant" and m.tool_calls:
            # Thread the actual `function_call` items back in first, matched by `call_id`, so a
            # later `function_call_output` has something to pair with in the same input array.
            for call in m.tool_calls:
                items.append({
                    "type": "function_call", "call_id": call.id, "name": call.name,
                    "arguments": json.dumps(call.arguments),
                })
            if m.content:
                items.append({"role": "assistant", "content": m.content})
            continue
        items.append({"role": m.role, "content": m.content})
    return instructions, items


def _from_responses_output(output: Iterable[Any]) -> AssistantTurn:
    text_parts: list[str] = []
    tool_calls: list[ToolCall] = []
    for item in output:
        item_type = getattr(item, "type", None)
        if item_type == "function_call":
            tool_calls.append(ToolCall(
                id=item.call_id, name=item.name, arguments=json.loads(item.arguments or "{}"),
            ))
        elif item_type == "message":
            for part in item.content:
                if getattr(part, "type", None) == "output_text":
                    text_parts.append(part.text)
    return AssistantTurn(content="\n".join(text_parts) or None, tool_calls=tuple(tool_calls))


@dataclass
class OfflineProvider:
    """No `OPENAI_API_KEY` in this environment: every `chat()` call refuses immediately so
    `AgentRuntime._chat` falls straight through to the response/transcript cache, the documented
    offline demo path -- instead of reaching an empty-script `MockProvider`, whose `chat()` raises a
    bare `AssertionError` that used to surface as an unhandled 500
    (docs/briefs/S6-agent-fixes.md #10)."""

    def chat(self, messages: Iterable[Message], tools: Iterable[ToolSpec], model: str) -> ProviderResult:
        raise ProviderUnavailable(
            "no OPENAI_API_KEY set -- serving from the offline transcript cache only"
        )


@dataclass
class MockProvider:
    """Deterministic scripted provider (docs/briefs/S6-lumen-agent.md): pops one pre-baked
    `ProviderResult`-shaped response per `chat()` call, in order. Used by every test and by any run
    with no `OPENAI_API_KEY` -- it never imports `openai`, never touches the network, and its
    default per-call cost is `0.0` so it can never trip the budget cap on its own (tests that need
    to exercise the budget cap construct a script with an explicit non-zero `cost_usd` instead, via
    `scripted_result`).

    `responses` is a list of callables (usually `lambda messages, tools: ...`) rather than plain
    values so a script can inspect what it was asked before deciding how to answer -- most tests
    just ignore the arguments and return a fixed turn.
    """

    responses: list[Callable[[list[Message], list[ToolSpec]], ProviderResult]] = field(
        default_factory=list
    )
    calls: list[tuple[list[Message], list[ToolSpec]]] = field(default_factory=list)

    def chat(self, messages: Iterable[Message], tools: Iterable[ToolSpec], model: str) -> ProviderResult:
        messages = list(messages)
        tools = list(tools)
        self.calls.append((messages, tools))
        if not self.responses:
            raise AssertionError("MockProvider script exhausted -- add another scripted response")
        return self.responses.pop(0)(messages, tools)


def _tokens_for_cost(model: str, cost_usd: float) -> int:
    """All simulated cost is put on output tokens (the pricier side for every model in the table);
    a test that needs an exact split can build a `ProviderResult` directly instead."""
    if cost_usd <= 0.0:
        return 0
    _, output_rate = _pricing_for(model)
    return round(cost_usd * 1_000_000 / output_rate) if output_rate > 0 else 0


def scripted_text(text: str, *, model: str = DEFAULT_FAST_MODEL, cost_usd: float = 0.0) -> Callable:
    output_tokens = _tokens_for_cost(model, cost_usd)
    return lambda messages, tools: ProviderResult(
        turn=AssistantTurn(content=text), model=model, input_tokens=0, output_tokens=output_tokens,
    )


def scripted_tool_call(
    name: str, arguments: dict[str, Any], *, call_id: str | None = None,
    model: str = DEFAULT_FAST_MODEL, cost_usd: float = 0.0,
) -> Callable:
    call_id = call_id or f"call_{name}"
    output_tokens = _tokens_for_cost(model, cost_usd)
    return lambda messages, tools: ProviderResult(
        turn=AssistantTurn(content=None, tool_calls=(ToolCall(call_id, name, arguments),)),
        model=model, input_tokens=0, output_tokens=output_tokens,
    )
