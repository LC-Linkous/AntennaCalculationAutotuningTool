##--------------------------------------------------------------------\
#   'tests/unit/test_import_smoke.py'
#   Phase 0.3: import every module across the CI matrix.
#   Cheap, catches numpy/pandas API drift and syntax errors instantly.
#
#   GUI modules (anything importing wx) are exercised only when wxPython is
#   importable, and are marked `gui`.
##--------------------------------------------------------------------\

import importlib
import pkgutil
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"

import conftest

# Real wxPython only — the headless stub (see tests/_wx_stub.py) supports the
# four core-module usages, not GUI construction.
HAVE_WX = not conftest.WX_IS_STUB


def _iter_modules():
    """Yield importable module names under src/, mirroring main.py's view."""
    for info in pkgutil.walk_packages([str(SRC)]):
        if info.ispkg:
            continue
        yield info.name
    # subpackages: walk directories that contain __init__ or are used as
    # namespace packages via sys.path (AntennaCAT uses plain directories)
    for py in SRC.rglob("*.py"):
        rel = py.relative_to(SRC)
        if rel.name == "__init__.py":
            continue
        name = ".".join(rel.with_suffix("").parts)
        yield name


ALL_MODULES = sorted(set(_iter_modules()))
NON_GUI = [m for m in ALL_MODULES if not m.startswith("gui")]
GUI = [m for m in ALL_MODULES if m.startswith("gui")]

# Modules with known import-time side effects or hard optional deps can be
# listed here with a reason; keep this list SHORT and reviewed.
KNOWN_SKIPS = {
    # e.g. "some.module": "reason",
}


@pytest.mark.parametrize("module_name", NON_GUI)
def test_import_non_gui_module(module_name, repo_root_cwd):
    if module_name in KNOWN_SKIPS:
        pytest.skip(KNOWN_SKIPS[module_name])
    try:
        importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        # Missing *third-party* dep in the running env is an environment
        # problem, not a code problem — skip with the reason visible.
        if e.name and not (SRC / e.name.split(".")[0]).exists():
            pytest.skip(f"third-party dependency not installed: {e.name}")
        raise


@pytest.mark.gui
@pytest.mark.skipif(not HAVE_WX, reason="wxPython not installed in this environment")
@pytest.mark.parametrize("module_name", GUI)
def test_import_gui_module(module_name, repo_root_cwd):
    if module_name in KNOWN_SKIPS:
        pytest.skip(KNOWN_SKIPS[module_name])
    importlib.import_module(module_name)
