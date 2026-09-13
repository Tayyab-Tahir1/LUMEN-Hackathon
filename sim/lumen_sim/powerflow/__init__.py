"""Synthetic MV/LV feeder physics (S4): pandapower networks per district/city and dispatch
validation against voltage/thermal limits (`docs/PLAN.md` §6.5 point 6, `docs/briefs/S4-lumen-api.md`).

This is a physics sanity check layered on top of the resilience-cell feeder graph the dispatch
engine already reasons about (`docs/ENGINE.md`); it does not replace or reproduce `FeederEdge`
topology (see `network.py`'s module docstring for the documented simplification).
"""
