"""M3: persona-to-cell assignment must be a pure, cross-process-stable function of the persona id
(no reliance on Python's per-process-salted `hash()`, which `PYTHONHASHSEED` randomizes by default).
"""

from __future__ import annotations

import subprocess
import sys

from lumen_sim.api.personas import PERSONAS, _stable_index

PY = sys.executable


def test_stable_index_is_pure_within_process():
    for persona_id in PERSONAS:
        first = _stable_index(persona_id, 37)
        second = _stable_index(persona_id, 37)
        assert first == second


def test_stable_index_matches_hashlib_directly():
    # The index must be derivable purely from sha256 of the key -- no dependency on any
    # process-local salt (which builtin `hash()` would introduce via PYTHONHASHSEED).
    import hashlib

    for persona_id in PERSONAS:
        digest = hashlib.sha256(persona_id.encode()).digest()
        expected = int.from_bytes(digest[:8], "big") % 37
        assert _stable_index(persona_id, 37) == expected


def test_stable_index_survives_process_restart_with_random_hash_seed():
    """The real bug: builtin `hash()` is salted per-process unless PYTHONHASHSEED is fixed, so the
    same persona id would map to a different cell after every server restart. Spawn two fresh
    subprocesses, each with hash randomization explicitly enabled (unset PYTHONHASHSEED / use
    "random"), and assert both compute the identical index as this process -- something the old
    `hash(persona.id) % len(cells)` implementation would fail intermittently."""
    persona_id = next(iter(PERSONAS))
    here = _stable_index(persona_id, 41)

    script = (
        "from lumen_sim.api.personas import _stable_index; "
        f"print(_stable_index({persona_id!r}, 41))"
    )
    results = set()
    for _ in range(2):
        proc = subprocess.run(
            [PY, "-c", script],
            capture_output=True, text=True, check=True,
            env={"PYTHONHASHSEED": "random", "PATH": "/usr/bin:/bin"},
        )
        results.add(int(proc.stdout.strip()))
    assert results == {here}


def test_build_persona_still_returns_a_valid_cell(monkeypatch=None):
    from lumen_sim.api.personas import build_persona

    for persona_id in PERSONAS:
        result = build_persona(persona_id)
        assert result["persona"] == persona_id
        assert isinstance(result["outage_group"], str)
