"""Process-wide in-memory "live mode" flag (docs/API.md "Live toggle") -- off by default, flipped
on by the first successful `POST /live/refresh` for this process's lifetime, or off explicitly via
`POST /live/refresh {"enable": false}` (S8 bug fix, Opus review MEDIUM #9 -- previously the only
way off was a process restart). A restart also resets it, the same in-memory-only tradeoff every
other store in this API layer already documents (`api/runs.py`'s `RunManager`,
`api/routes_citizen.py`'s stores).
"""

from __future__ import annotations

_live_mode = False


def is_live() -> bool:
    return _live_mode


def set_live(value: bool) -> None:
    global _live_mode
    _live_mode = value


def reset() -> None:
    """Test-only: resets the flag between tests, mirroring `rate_limit.reset_rate_limits`."""
    set_live(False)
