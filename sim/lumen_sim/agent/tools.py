"""The agent's tool surface (docs/PLAN.md §6.10, docs/briefs/S6-lumen-agent.md): safe, read-mostly
functions the LLM may call. Every tool takes a `ToolContext` (the shared `RunManager`/
`CompareManager`) plus its own JSON-schema-declared arguments and returns a plain JSON-able dict --
never a live object -- so a tool result can always be logged verbatim to the audit trail and fed
back to the model as a `role="tool"` message.

No tool here can touch a breaker or a T0/T0-D change (PLAN §6.10's L3 "never"): there is simply no
such tool defined, and `agent.runtime.AgentRuntime.invoke_tool` refuses any name not in `TOOLS`
outright, so a hallucinated call to e.g. `operate_breaker` refuses the same way an unknown tool
name does, before this module is ever consulted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict

from lumen_sim.agent.autonomy import TOOL_AUTONOMY
from lumen_sim.agent.llm import ToolSpec
from lumen_sim.agent.proposals import KpiDelta, ProposalCard, initial_status
from lumen_sim.api.compare import CompareManager
from lumen_sim.api.registry import CONTROLLER_NAMES, scenario_ids
from lumen_sim.api.runs import Run, RunManager
from lumen_sim.risk.actions import ACTIONS, ReadinessAction
from lumen_sim.risk.state_machine import RiskState
from lumen_sim.scenarios.risk_timeline import risk_signals_by_tick

ALERT_LANGUAGES = ("et", "ru", "uk", "es", "en")
_CITIZEN_TOPIC_KEYWORDS = ("power", "outage", "restore", "restoration", "shelter", "status", "safe")


@dataclass(frozen=True)
class ToolContext:
    run_manager: RunManager
    compare_manager: CompareManager


class ToolError(Exception):
    """Raised by a tool handler for a well-formed refusal (e.g. an ungrounded citizen question) --
    distinct from an unknown-tool-name refusal, which never reaches a handler at all."""


def _run_or_raise(ctx: ToolContext, run_id: str) -> Run:
    run = ctx.run_manager.get(run_id)
    if run is None:
        raise ToolError(f"no run {run_id}")
    return run


def _latest_tick_index(run: Run) -> int | None:
    return len(run.ticks) - 1 if run.ticks else None


# ---------------------------------------------------------------------------------------------
# L0: observe


def get_state(ctx: ToolContext, run_id: str) -> dict[str, Any]:
    run = _run_or_raise(ctx, run_id)
    idx = _latest_tick_index(run)
    if idx is None:
        return {"run_id": run_id, "status": run.status, "ticks_completed": 0}
    tick = run.ticks[idx]
    risk_state = list(RiskState)[int(tick.risk.get("state", 0))]
    return {
        "run_id": run_id, "scenario_id": run.scenario_id, "controller_name": run.controller_name,
        "status": run.status, "tick": tick.tick, "ticks_completed": len(run.ticks),
        "risk_state": risk_state.value, "degraded_mode": bool(tick.risk.get("degraded_mode", 0.0)),
        "n_islands": len(tick.islands), "energised_cell_count": len(tick.energised_cell_ids),
        "dark_cell_count": len(run.ctx.city.cells) - len(tick.energised_cell_ids),
        "grid_import_kw": tick.grid_import_kw, "kpis": run.kpis,
    }


def watch_feeds(ctx: ToolContext, run_id: str) -> dict[str, Any]:
    """Every precursor signal active at the run's latest computed tick, fused into one list --
    "fusing fragmented feeds into one picture" (docs/PLAN.md §6.10)."""
    run = _run_or_raise(ctx, run_id)
    idx = _latest_tick_index(run)
    if idx is None:
        return {"run_id": run_id, "signals": []}
    tick = run.ticks[idx]
    signals_by_tick = risk_signals_by_tick(run.scenario_id, run.ctx.scenario, run.n_ticks)
    signals = signals_by_tick.get(idx, ())
    return {
        "run_id": run_id, "tick": tick.tick,
        "signals": [
            {
                "id": s.id, "family": s.family, "label": s.label, "value": s.value, "unit": s.unit,
                "source": s.source, "lead_time_h": s.lead_time_h,
                "severity": int(tick.risk.get(f"signal:{s.id}", 0.0)),
            }
            for s in signals
        ],
    }


def run_scenario(
    ctx: ToolContext, scenario_id: str, controller_name: str = "lumen_milp", max_ticks: int | None = None,
) -> dict[str, Any]:
    if scenario_id not in scenario_ids():
        raise ToolError(f"unknown scenario id {scenario_id!r}")
    if controller_name not in CONTROLLER_NAMES:
        raise ToolError(f"unknown controller {controller_name!r}")
    run = ctx.run_manager.create(scenario_id, controller_name, max_ticks)
    return {"run_id": run.id, "status": run.status, "n_ticks": run.n_ticks}


def compare_runs(ctx: ToolContext, scenario_id: str, max_ticks: int | None = None) -> dict[str, Any]:
    if scenario_id not in scenario_ids():
        raise ToolError(f"unknown scenario id {scenario_id!r}")
    compare = ctx.compare_manager.create(scenario_id, max_ticks)
    return {"compare_id": compare.id, "status": compare.status, "controllers": list(CONTROLLER_NAMES)}


def explain_decision(ctx: ToolContext, run_id: str, tick: int) -> dict[str, Any]:
    run = _run_or_raise(ctx, run_id)
    if tick < 0 or tick >= len(run.ticks):
        raise ToolError(f"tick {tick} not computed for run {run_id}")
    record = run.ticks[tick]
    served = sum(c.essential_served_kw for c in record.cells)
    shed = sum(c.essential_shed_kw for c in record.cells)
    return {
        "run_id": run_id, "tick": tick, "islanding_mode": record.islanding_mode,
        "essential_served_kw": served, "essential_shed_kw": shed,
        "islands": [
            {
                "dark_cell_ids": i.dark_cell_ids, "anchor_cell_id": i.anchor_cell_id,
                "anchor_asset_id": i.anchor_asset_id, "grid_forming_kw": i.grid_forming_kw,
            }
            for i in record.islands
        ],
        "planned_vs_applied": [p.model_dump() for p in record.planned_vs_applied],
        "alerts": [a.model_dump() for a in record.alerts],
    }


def incident_report(ctx: ToolContext, run_id: str) -> dict[str, Any]:
    run = _run_or_raise(ctx, run_id)
    transitions = _risk_transitions(run)
    return {
        "run_id": run_id, "scenario_id": run.scenario_id, "status": run.status,
        "ticks_completed": len(run.ticks), "kpis": run.kpis, "risk_transitions": transitions,
        "actions_decided": [
            {"action_id": d.action_id, "decision": d.decision, "tick": d.tick} for d in run.actions_log
        ],
    }


def _risk_transitions(run: Run) -> list[dict[str, Any]]:
    states = list(RiskState)
    transitions = []
    previous = 0
    for record in run.ticks:
        current = int(record.risk.get("state", 0))
        if current != previous:
            transitions.append({
                "tick": record.tick, "from_state": states[previous].value, "to_state": states[current].value,
            })
            previous = current
    return transitions


def answer_citizen(ctx: ToolContext, run_id: str, cell_id: str, question: str) -> dict[str, Any]:
    """Grounded only in Lumen state (docs/PLAN.md §6.10): refuses a `cell_id` outside the run's city
    and a question with no matching grounded topic, rather than letting the model free-associate."""
    run = _run_or_raise(ctx, run_id)
    if cell_id not in {c.id for c in run.ctx.city.cells}:
        return {"grounded": False, "reason": f"no cell {cell_id!r} in this city -- cannot answer"}
    if not any(kw in question.lower() for kw in _CITIZEN_TOPIC_KEYWORDS):
        return {
            "grounded": False,
            "reason": "question is not about power status/restoration/shelter -- refusing rather "
            "than answering off-state",
        }
    idx = _latest_tick_index(run)
    if idx is None:
        return {"grounded": True, "cell_id": cell_id, "status": "no ticks computed yet"}
    tick = run.ticks[idx]
    energised = cell_id in tick.energised_cell_ids
    return {
        "grounded": True, "cell_id": cell_id, "tick": tick.tick, "energised": energised,
        "activated_shelter_ids": tick.activated_shelter_ids,
    }


# ---------------------------------------------------------------------------------------------
# L1: recommend


def raise_state(ctx: ToolContext, run_id: str, to_state: str, rationale: str) -> dict[str, Any]:
    run = _run_or_raise(ctx, run_id)
    if to_state not in {s.value for s in RiskState}:
        raise ToolError(f"unknown risk state {to_state!r}")
    idx = _latest_tick_index(run)
    tick = run.ticks[idx].tick if idx is not None else 0
    return {"run_id": run_id, "tick": tick, "raised_to": to_state, "rationale": rationale}


def propose_dispatch(ctx: ToolContext, run_id: str) -> dict[str, Any]:
    """Surfaces the MILP's own plan for the run's latest computed tick as a review card -- if `run`
    wasn't created with `lumen_milp`, starts a companion run instead of re-deriving a plan by hand
    (`lumen_sim.optim` already computed one when that run executed; this tool never re-solves)."""
    run = _run_or_raise(ctx, run_id)
    if run.controller_name != "lumen_milp":
        companion = ctx.run_manager.create(run.scenario_id, "lumen_milp", run.n_ticks)
        return {
            "status": "pending", "run_id": companion.id,
            "note": f"run {run_id} uses {run.controller_name!r}; started {companion.id} "
            "(lumen_milp) to get a dispatch plan",
        }
    idx = _latest_tick_index(run)
    if idx is None:
        return {"status": "pending", "run_id": run_id, "note": "no ticks computed yet"}
    record = run.ticks[idx]
    setpoints = [
        {"asset_id": d.asset_id, "kind": d.kind, "setpoint_kw": d.setpoint_kw, "produced_kw": d.produced_kw}
        for d in record.der if d.setpoint_kw or d.produced_kw
    ]
    served = sum(c.essential_served_kw for c in record.cells)
    shed = sum(c.essential_shed_kw for c in record.cells)
    # "Before" is the previous computed tick's own totals (or this tick's, on the very first one) --
    # a cheap, always-available baseline for the card's KPI table, not a re-solved counterfactual.
    prev_record = run.ticks[idx - 1] if idx > 0 else record
    prev_served = sum(c.essential_served_kw for c in prev_record.cells)
    prev_shed = sum(c.essential_shed_kw for c in prev_record.cells)
    proposal = ProposalCard(
        run_id=run_id, tick=record.tick, autonomy=TOOL_AUTONOMY["propose_dispatch"],
        status=initial_status(TOOL_AUTONOMY["propose_dispatch"]),
        title=f"MILP dispatch plan at tick {record.tick}",
        why_now=f"{len(record.islands)} island(s) active, {shed:.0f} kW essential shed",
        kpi_deltas=[
            KpiDelta(label="Essential served", before=prev_served, after=served, unit="kW"),
            KpiDelta(label="Essential shed", before=prev_shed, after=shed, unit="kW"),
        ],
        setpoints=setpoints,
        evidence=[f"islands={len(record.islands)}", f"islanding_mode={record.islanding_mode}"],
        tool_name="propose_dispatch",
    )
    return {"status": "ok", "proposal": proposal.model_dump(mode="json")}


def propose_shedding(ctx: ToolContext, run_id: str, cell_ids: list[str], note: str) -> dict[str, Any]:
    run = _run_or_raise(ctx, run_id)
    unknown = set(cell_ids) - {c.id for c in run.ctx.city.cells}
    if unknown:
        raise ToolError(f"unknown cell ids {sorted(unknown)}")
    idx = _latest_tick_index(run)
    tick = run.ticks[idx].tick if idx is not None else 0
    proposal = ProposalCard(
        run_id=run_id, tick=tick, autonomy=TOOL_AUTONOMY["propose_shedding"],
        status=initial_status(TOOL_AUTONOMY["propose_shedding"]),
        title=f"Shed {len(cell_ids)} cell(s)", why_now=note,
        setpoints=[{"cell_id": c, "op": "shed"} for c in cell_ids],
        evidence=[note], tool_name="propose_shedding",
    )
    return {"status": "ok", "proposal": proposal.model_dump(mode="json")}


# ---------------------------------------------------------------------------------------------
# L2: act within a pre-approved playbook, with a veto window


def assign_hubs(
    ctx: ToolContext, run_id: str, hub_assignments: list[dict[str, str]], note: str,
) -> dict[str, Any]:
    """`hub_assignments`: `[{"asset_id": ..., "site_id": ...}, ...]` -- pre-approved playbook
    (PLAN §6.10's "assign hubs" L2 example). Lands `pending_veto`, never applied automatically."""
    run = _run_or_raise(ctx, run_id)
    idx = _latest_tick_index(run)
    tick = run.ticks[idx].tick if idx is not None else 0
    proposal = ProposalCard(
        run_id=run_id, tick=tick, autonomy=TOOL_AUTONOMY["assign_hubs"],
        status=initial_status(TOOL_AUTONOMY["assign_hubs"]),
        title=f"Assign {len(hub_assignments)} asset(s) to hubs", why_now=note,
        setpoints=hub_assignments, evidence=[note], tool_name="assign_hubs",
    )
    return {"status": "ok", "proposal": proposal.model_dump(mode="json")}


def draft_alert(
    ctx: ToolContext, run_id: str, segment: str, texts: list[dict[str, str]], channel: str = "pwa_push",
) -> dict[str, Any]:
    """`texts`: `[{"language": "et", "text": "..."}, ...]` -- an array of fixed-shape objects, not a
    `{lang: text}` dict: the OpenAI Responses API's `strict` structured-output mode rejects an
    open-ended `additionalProperties`-typed object outright ("Invalid schema ... 'required' is
    required to be supplied and to be an array including every key in properties" is the surface
    error it raises for one), so a dynamic key set has to be an array instead. The model composes
    each language's copy as a tool argument; this tool only validates and packages it as a
    reviewable draft (PLAN §6.10's "prepared alerts" L2 example -- drafted, never sent here)."""
    languages = [row["language"] for row in texts]
    unknown = set(languages) - set(ALERT_LANGUAGES)
    if unknown:
        raise ToolError(f"unsupported language codes {sorted(unknown)}")
    if not texts:
        raise ToolError("texts must include at least one language")
    run = _run_or_raise(ctx, run_id)
    idx = _latest_tick_index(run)
    tick = run.ticks[idx].tick if idx is not None else 0
    proposal = ProposalCard(
        run_id=run_id, tick=tick, autonomy=TOOL_AUTONOMY["draft_alert"],
        status=initial_status(TOOL_AUTONOMY["draft_alert"]),
        title=f"Alert draft for {segment}", why_now=f"channel={channel}",
        setpoints=[
            {"segment": segment, "channel": channel, "language": row["language"], "text": row["text"]}
            for row in texts
        ],
        evidence=[f"languages={sorted(languages)}"], tool_name="draft_alert",
    )
    return {
        "status": "ok", "proposal": proposal.model_dump(mode="json"), "languages": sorted(languages),
    }


# ---------------------------------------------------------------------------------------------
# Specs (JSON schema, `strict`-compatible: every property required, `additionalProperties: false`)

TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("get_state", "Current status, risk state and island summary for a run.", {
        "type": "object", "properties": {"run_id": {"type": "string"}},
        "required": ["run_id"], "additionalProperties": False,
    }),
    ToolSpec("watch_feeds", "Active precursor signals fused into one list for a run.", {
        "type": "object", "properties": {"run_id": {"type": "string"}},
        "required": ["run_id"], "additionalProperties": False,
    }),
    ToolSpec("raise_state", "Recommend escalating the risk state, with a written rationale.", {
        "type": "object",
        "properties": {
            "run_id": {"type": "string"},
            "to_state": {"type": "string", "enum": [s.value for s in RiskState]},
            "rationale": {"type": "string"},
        },
        "required": ["run_id", "to_state", "rationale"], "additionalProperties": False,
    }),
    ToolSpec("run_scenario", "Start a new simulation run for a scenario id.", {
        "type": "object",
        "properties": {
            "scenario_id": {"type": "string"},
            "controller_name": {"type": "string", "enum": list(CONTROLLER_NAMES)},
            "max_ticks": {"type": ["integer", "null"]},
        },
        "required": ["scenario_id", "controller_name", "max_ticks"], "additionalProperties": False,
    }),
    ToolSpec("compare_runs", "Run every controller on one scenario for a like-for-like comparison.", {
        "type": "object",
        "properties": {"scenario_id": {"type": "string"}, "max_ticks": {"type": ["integer", "null"]}},
        "required": ["scenario_id", "max_ticks"], "additionalProperties": False,
    }),
    ToolSpec("propose_dispatch", "Surface the MILP's dispatch plan for a run as a review card.", {
        "type": "object", "properties": {"run_id": {"type": "string"}},
        "required": ["run_id"], "additionalProperties": False,
    }),
    ToolSpec("propose_shedding", "Propose shedding specific cells, with a rationale.", {
        "type": "object",
        "properties": {
            "run_id": {"type": "string"},
            "cell_ids": {"type": "array", "items": {"type": "string"}},
            "note": {"type": "string"},
        },
        "required": ["run_id", "cell_ids", "note"], "additionalProperties": False,
    }),
    ToolSpec("assign_hubs", "Propose assigning mobile assets to hub sites.", {
        "type": "object",
        "properties": {
            "run_id": {"type": "string"},
            "hub_assignments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"asset_id": {"type": "string"}, "site_id": {"type": "string"}},
                    "required": ["asset_id", "site_id"], "additionalProperties": False,
                },
            },
            "note": {"type": "string"},
        },
        "required": ["run_id", "hub_assignments", "note"], "additionalProperties": False,
    }),
    ToolSpec("draft_alert", "Draft a multilingual alert for a citizen/operator segment.", {
        "type": "object",
        "properties": {
            "run_id": {"type": "string"}, "segment": {"type": "string"},
            "texts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "language": {"type": "string", "enum": list(ALERT_LANGUAGES)},
                        "text": {"type": "string"},
                    },
                    "required": ["language", "text"], "additionalProperties": False,
                },
            },
            "channel": {"type": "string", "enum": ["pwa_push", "sms", "cell_broadcast", "radio"]},
        },
        "required": ["run_id", "segment", "texts", "channel"], "additionalProperties": False,
    }),
    ToolSpec("explain_decision", "Plain-facts explanation of one tick's dispatch decision.", {
        "type": "object", "properties": {"run_id": {"type": "string"}, "tick": {"type": "integer"}},
        "required": ["run_id", "tick"], "additionalProperties": False,
    }),
    ToolSpec("incident_report", "Structured after-action summary for a run.", {
        "type": "object", "properties": {"run_id": {"type": "string"}},
        "required": ["run_id"], "additionalProperties": False,
    }),
    ToolSpec("answer_citizen", "Answer a citizen's question, grounded only in Lumen state.", {
        "type": "object",
        "properties": {
            "run_id": {"type": "string"}, "cell_id": {"type": "string"}, "question": {"type": "string"},
        },
        "required": ["run_id", "cell_id", "question"], "additionalProperties": False,
    }),
)

TOOL_HANDLERS: dict[str, Any] = {
    "get_state": get_state,
    "watch_feeds": watch_feeds,
    "raise_state": raise_state,
    "run_scenario": run_scenario,
    "compare_runs": compare_runs,
    "propose_dispatch": propose_dispatch,
    "propose_shedding": propose_shedding,
    "assign_hubs": assign_hubs,
    "draft_alert": draft_alert,
    "explain_decision": explain_decision,
    "incident_report": incident_report,
    "answer_citizen": answer_citizen,
}

assert set(TOOL_HANDLERS) == set(TOOL_AUTONOMY) == {t.name for t in TOOL_SPECS}, (
    "every tool needs a handler, an autonomy level and a spec -- see agent/autonomy.py"
)


# ---------------------------------------------------------------------------------------------
# Argument validation (docs/briefs/S6-agent-fixes.md #6): model-supplied `arguments` are untrusted
# input, exactly like a request body -- `AgentRuntime.invoke_tool` validates every call against the
# matching model here *before* splatting it into a handler, so a malformed or hallucinated call
# (missing key, wrong type, an extra field `strict` mode should have blocked but didn't) is refused
# and audited as a `tool_refused`, never a `KeyError`/`TypeError` escaping as an unhandled 500. The
# same models validate a tool call replayed from the on-disk transcript cache, so a hand-edited or
# stale cache file fails the same closed way a bad live call would.


class _StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GetStateArgs(_StrictArgs):
    run_id: str


class WatchFeedsArgs(_StrictArgs):
    run_id: str


class RaiseStateArgs(_StrictArgs):
    run_id: str
    to_state: str
    rationale: str


class RunScenarioArgs(_StrictArgs):
    scenario_id: str
    controller_name: str = "lumen_milp"
    max_ticks: int | None = None


class CompareRunsArgs(_StrictArgs):
    scenario_id: str
    max_ticks: int | None = None


class ProposeDispatchArgs(_StrictArgs):
    run_id: str


class ProposeSheddingArgs(_StrictArgs):
    run_id: str
    cell_ids: list[str]
    note: str


class HubAssignmentArgs(_StrictArgs):
    asset_id: str
    site_id: str


class AssignHubsArgs(_StrictArgs):
    run_id: str
    hub_assignments: list[HubAssignmentArgs]
    note: str


class AlertTextArgs(_StrictArgs):
    language: str
    text: str


class DraftAlertArgs(_StrictArgs):
    run_id: str
    segment: str
    texts: list[AlertTextArgs]
    channel: str = "pwa_push"


class ExplainDecisionArgs(_StrictArgs):
    run_id: str
    tick: int


class IncidentReportArgs(_StrictArgs):
    run_id: str


class AnswerCitizenArgs(_StrictArgs):
    run_id: str
    cell_id: str
    question: str


TOOL_ARGS: dict[str, type[_StrictArgs]] = {
    "get_state": GetStateArgs,
    "watch_feeds": WatchFeedsArgs,
    "raise_state": RaiseStateArgs,
    "run_scenario": RunScenarioArgs,
    "compare_runs": CompareRunsArgs,
    "propose_dispatch": ProposeDispatchArgs,
    "propose_shedding": ProposeSheddingArgs,
    "assign_hubs": AssignHubsArgs,
    "draft_alert": DraftAlertArgs,
    "explain_decision": ExplainDecisionArgs,
    "incident_report": IncidentReportArgs,
    "answer_citizen": AnswerCitizenArgs,
}

assert set(TOOL_ARGS) == set(TOOL_HANDLERS), (
    "every tool needs an argument-validation model too -- see invoke_tool in runtime.py"
)

# Readiness actions (`risk.actions.ACTIONS`) are data the operator/agent presents, not a tool the
# LLM calls -- re-exported here so `runtime.py` can cite them in a `raise_state` proposal's evidence
# without a second import path.
READINESS_ACTIONS: tuple[ReadinessAction, ...] = ACTIONS
