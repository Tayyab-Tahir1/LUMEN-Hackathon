"""HiGHS backend for the dispatch MILP, with MIP warm starting.

`pulp.HiGHS` (the in-process `highspy` binding -- `HiGHS_CMD` needs a `highs` executable that is
not on this machine's PATH) exposes no warm-start hook, so `WarmStartHiGHS` overrides `callSolver`
to push the previous tick's solution into the HiGHS model as a MIP start before `run()`. On a
rolling horizon consecutive problems differ by one tick, so the previous incumbent is almost
always feasible and the branch-and-bound tree starts from a good bound.
"""

from __future__ import annotations

import time

import highspy
import numpy as np
import pulp

_LIMIT_STATUSES = frozenset(
    {highspy.HighsModelStatus.kTimeLimit, highspy.HighsModelStatus.kIterationLimit}
)


def classify_status(model_status: highspy.HighsModelStatus, has_incumbent: bool) -> str:
    """HiGHS's own verdict, not pulp's.

    pulp maps `kTimeLimit` and `kIterationLimit` to `LpStatusOptimal` whether or not the search found
    any feasible point, which would let a controller apply an unsolved schedule as if it were optimal.
    """
    if model_status == highspy.HighsModelStatus.kOptimal:
        return "Optimal"
    if model_status in _LIMIT_STATUSES:
        return "Feasible" if has_incumbent else "TimeLimitNoIncumbent"
    return model_status.name.removeprefix("k")


class WarmStartHiGHS(pulp.HiGHS):
    """`pulp.HiGHS` plus an optional `{variable name: value}` MIP start."""

    def __init__(self, warm_start: dict[str, float] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.warm_start = warm_start or {}
        self.search_seconds = 0.0
        self.status_name = "NotSolved"

    def callSolver(self, lp):  # noqa: N802 -- pulp's camelCase hook name
        self._apply_warm_start(lp)
        started = time.perf_counter()
        super().callSolver(lp)
        # HiGHS's own search time -- the part the time limit governs. The wall time around
        # `LpProblem.solve` also includes translating the pulp model into HiGHS rows and columns.
        self.search_seconds = time.perf_counter() - started
        has_incumbent = (
            lp.solverModel.getInfo().primal_solution_status
            == highspy.SolutionStatus.kSolutionStatusFeasible
        )
        self.status_name = classify_status(lp.solverModel.getModelStatus(), has_incumbent)

    def _apply_warm_start(self, lp) -> None:
        if not self.warm_start:
            return
        indices: list[int] = []
        values: list[float] = []
        for variable in lp.variables():
            value = self.warm_start.get(variable.name)
            index = getattr(variable, "index", None)
            if value is None or index is None:
                continue
            indices.append(int(index))
            values.append(float(value))
        if not indices:
            return
        lp.solverModel.setSolution(
            len(indices), np.array(indices, dtype=np.int32), np.array(values, dtype=np.float64)
        )


def shift_warm_start(values: dict[str, float], fine_ticks: int) -> dict[str, float]:
    """Moves the previous tick's incumbent one tick earlier inside the native-resolution head.

    On a rolling horizon the plan for model tick `t + 1` of the last solve is the best guess for
    tick `t` of this one. Only the head is shifted: tail intervals are longer than one native tick,
    so their values are reused unshifted. Every variable name ends in `_<tick>` (`model._sid`).
    """
    if fine_ticks <= 1:
        return dict(values)
    shifted: dict[str, float] = {}
    for name, value in values.items():
        prefix, _, suffix = name.rpartition("_")
        if not suffix.isdigit():
            shifted[name] = value
            continue
        tick = int(suffix)
        if 1 <= tick <= fine_ticks - 1:
            shifted[f"{prefix}_{tick - 1}"] = value
        if tick >= fine_ticks - 1:
            shifted[name] = value
    return shifted


def build_solver(
    time_limit_s: float, mip_gap: float, warm_start: dict[str, float] | None = None
) -> WarmStartHiGHS:
    """A configured HiGHS instance. A non-positive time limit still reaches the solver, which
    reports `kTimeLimit` immediately -- that is the path `MilpController`'s fallback test uses.

    One thread and a fixed seed make a solve that closes its gap reproducible between runs, so two
    consecutive replay regenerations agree; a solve stopped by the time limit still depends on how
    far the search got.
    """
    return WarmStartHiGHS(
        warm_start=warm_start,
        msg=False,
        timeLimit=max(0.0, float(time_limit_s)),
        gapRel=max(0.0, float(mip_gap)),
        threads=1,
        random_seed=1,
    )
