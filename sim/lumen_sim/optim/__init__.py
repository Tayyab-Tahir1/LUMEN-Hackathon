"""Rolling-horizon MILP dispatch: problem specification, model, solver and controller.

`docs/MODEL.md` carries the full formulation and symbol table; `problem.py` is the
solver-agnostic input, `model.py` builds and solves it, `controller.py` plugs it into the
engine's `Controller` protocol (see docs/ENGINE.md).
"""
