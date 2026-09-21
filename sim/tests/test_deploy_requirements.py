"""Mechanical check that `deploy/requirements-api.txt` can actually boot the API container (S8
pilot fix round 1 item 1): `lumen_sim.api.app` failed to import in the container because `pulp`
(the MILP modelling frontend `optim/model.py`/`optim/solver.py` import) and `PyYAML`
(`lumen_sim.plant.point_map`'s config loader) were never added to that file -- `sim/pyproject.toml`
never declared them either (its own top comment says most of this stack was hand-installed into
the `lumen` conda env, never captured anywhere).

Importing every top-level third-party name reachable from `lumen_sim.api.app` and checking it
against the FULL transitive dependency closure of `requirements-api.txt` (not just the file's own
direct listing) is what catches this: a package pulled in only as someone else's dependency
(`pandera`, `cachebox`, `deepdiff`, ... -- pandapower's own transitive deps) is correctly NOT
flagged, while a package our own code imports directly but nobody's dependency chain provides is.
"""

from __future__ import annotations

import importlib.metadata as metadata
import re
import subprocess
import sys
from pathlib import Path

import pytest

REQUIREMENTS_PATH = Path(__file__).resolve().parents[2] / "deploy" / "requirements-api.txt"

# Import names that don't match their PyPI distribution name closely enough for
# `importlib.metadata.packages_distributions()` to be trusted blindly, or that are genuinely not
# pip packages at all (compiled extension modules, the interpreter's own sysconfig cache, etc.).
_NOT_PIP_PACKAGES = frozenset(
    {
        "lumen_sim",  # this project itself
        "tests",  # this test package itself (pytest's own rootdir package)
        "__main__",  # the pytest entry point / whatever process ran this
        "_csparsetools", "_cython_3_1_4", "_cython_3_2_4", "_cython_3_2_9", "_cython_3_3_0",
        "_cyutility", "_moduleTNC", "_ni_label", "_sysconfigdata__darwin_darwin",
        "cython_runtime",
    }
)
_NOT_PIP_PACKAGE_PREFIXES = ("__editable__",)  # pip editable-install import finder modules


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _root_packages_from_requirements() -> list[str]:
    roots = []
    for line in REQUIREMENTS_PATH.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        pkg = re.split(r"[<>=!~\[]", line, maxsplit=1)[0].strip()
        if pkg:
            roots.append(pkg)
    return roots


def _transitive_closure(roots: list[str]) -> set[str]:
    seen: set[str] = set()
    queue = list(roots)
    while queue:
        name = queue.pop()
        normalised = _normalise(name)
        if normalised in seen:
            continue
        seen.add(normalised)
        try:
            requires = metadata.requires(name) or []
        except metadata.PackageNotFoundError:
            continue
        for requirement in requires:
            pkg = re.split(r"[;<>=!~\[ ]", requirement, maxsplit=1)[0].strip()
            if pkg:
                queue.append(pkg)
    return seen


_MODULE_WALK_SCRIPT = """
import sys
import lumen_sim.api.app  # noqa: F401 -- importing pulls in everything the app needs
stdlib = set(sys.stdlib_module_names)
names = {
    name.split(".")[0]
    for name in sys.modules
    if name.split(".")[0] not in stdlib and not name.startswith("_pytest")
}
print(",".join(sorted(names)))
"""


def _third_party_top_level_modules() -> set[str]:
    """Runs the import + `sys.modules` walk in a fresh subprocess, not this test process.

    A snapshot of *this* process's `sys.modules` under the full test suite includes every module
    any other test file happened to import earlier in the same pytest run (e.g. `test_plant_
    emulator.py` importing `scripts.scada_emulator` directly) -- none of which `lumen_sim.api.app`
    itself pulls in. That produced false failures here (`scada_emulator`, `__mp_main__`,
    `_cython_3_2_5`) that only ever showed up running the full suite, never this file alone. A
    subprocess that imports nothing but `lumen_sim.api.app` has no such cross-test contamination.
    """
    result = subprocess.run(
        [sys.executable, "-c", _MODULE_WALK_SCRIPT], capture_output=True, text=True, check=True
    )
    names = result.stdout.strip()
    return set(names.split(",")) if names else set()


def test_every_third_party_import_is_covered_by_requirements_api_txt():
    closure = _transitive_closure(_root_packages_from_requirements())
    top_level_modules = _third_party_top_level_modules()
    package_distributions = metadata.packages_distributions()

    uncovered = []
    for module in sorted(top_level_modules):
        if module in _NOT_PIP_PACKAGES or module.startswith(_NOT_PIP_PACKAGE_PREFIXES):
            continue
        distributions = package_distributions.get(module, [module])
        if not any(_normalise(d) in closure for d in distributions):
            uncovered.append((module, distributions))

    assert not uncovered, (
        f"modules imported by lumen_sim.api.app with no matching entry in "
        f"{REQUIREMENTS_PATH.name}'s dependency closure: {uncovered}"
    )


def test_pulp_and_pyyaml_are_pinned():
    """Named regression test for the specific container-boot failure this round fixes."""
    roots = {_normalise(p) for p in _root_packages_from_requirements()}
    assert "pulp" in roots
    assert "pyyaml" in roots


@pytest.mark.parametrize("module_name", ["pulp", "yaml"])
def test_previously_missing_module_actually_imports(module_name):
    __import__(module_name)
