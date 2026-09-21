"""The plant port: everything on the far side of the controller seam (docs/LIVE.md).

`engine/` is the simulator's physics. `plant/` is what lets the *same* controllers run against
something that is not the simulator -- a historical SCADA export, a live read-only feed, or a
CSMS that accepts charging profiles. Nothing in this package is imported by `engine/`.
"""
