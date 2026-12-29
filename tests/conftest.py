##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   'tests/conftest.py'
#   Shared pytest fixtures and configuration (build plan Phase 0 / §6.1)
#
#   Key conventions established here:
#     * `src/` is added to sys.path so tests import modules exactly the way
#       main.py does (direct-from-source is the permanently supported channel).
#     * Tests that touch CWD-relative resources (e.g. ANSYS code templates,
#       which are loaded via os.path.join('src', ...)) use the `repo_root_cwd`
#       fixture. New code should prefer the Phase 5/7 resource helper instead.
#     * `--update-golden` regenerates golden fixtures instead of comparing,
#       so intentional output changes are a one-command update whose diff
#       appears in code review.
##--------------------------------------------------------------------\

import os
import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = REPO_ROOT / "src"

# Per-user program dirs (config_local.json, recents) must never be the real
# ones during tests. antennaCAT_config reads this at import time.
import tempfile as _tempfile
os.environ.setdefault("ANTENNACAT_HOME", _tempfile.mkdtemp(prefix="antennacat-tests-"))

# Import bootstrap: mirror how main.py sees the world (source-run channel).
for p in (str(SRC_ROOT), str(Path(__file__).resolve().parent)):  # src/ and tests/ (harness modules)
    if p not in sys.path:
        sys.path.insert(0, p)

# TEMPORARY (Phase 0 -> deleted in Phase 5): several core modules import wx
# at module level (see tests/_wx_stub.py header). On headless environments
# without wxPython, install a minimal stub so core modules stay testable.
# Real wx always wins when present; `gui`-marked tests skip under the stub.
try:
    import wx  # noqa: F401
    WX_IS_STUB = False
except Exception:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _wx_stub
    _wx_stub.install()
    WX_IS_STUB = True


def pytest_addoption(parser):
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="Regenerate golden fixture files from current output instead of comparing.",
    )


@pytest.fixture
def update_golden(request):
    return request.config.getoption("--update-golden")


@pytest.fixture
def repo_root_cwd(monkeypatch):
    """Run a test from the repository root.

    Several modules load resources with CWD-relative paths (e.g.
    templateGen_Design.py joins 'src/simulation_integrator/...'). Until the
    Phase 5/7 resource helper lands, tests exercising those paths must run
    from the repo root, matching how main.py is launched in development.
    """
    monkeypatch.chdir(REPO_ROOT)
    return REPO_ROOT


@pytest.fixture
def golden_dir():
    d = Path(__file__).resolve().parent / "golden" / "fixtures"
    d.mkdir(parents=True, exist_ok=True)
    return d


def assert_matches_golden(text, golden_path, update):
    """Byte-for-byte comparison against a stored known-good file.

    On mismatch, writes the received text next to the golden file as
    '<name>.received' so the diff can be inspected with any diff tool.
    """
    golden_path = Path(golden_path)
    if update or not golden_path.exists():
        golden_path.write_text(text, encoding="utf-8", newline="\n")
        if update:
            return  # explicitly regenerating; nothing to compare
        pytest.skip(
            f"Golden file {golden_path.name} did not exist and was created. "
            "Review it, commit it, and re-run."
        )
    expected = golden_path.read_text(encoding="utf-8")
    if text != expected:
        received = golden_path.with_suffix(golden_path.suffix + ".received")
        received.write_text(text, encoding="utf-8", newline="\n")
        raise AssertionError(
            f"Output differs from golden file {golden_path.name}.\n"
            f"Received output written to {received.name}.\n"
            "If the change is intentional, re-run with --update-golden and "
            "commit the updated fixture."
        )


# ---------------------------------------------------------------------------
# Analytic optimization problems (shared by baseline + future contract tests)
# ---------------------------------------------------------------------------

def _himmelblau(X, NO_OF_OUTS=1):
    """Himmelblau's function, AntennaCAT objective-function convention:
    takes a position array, returns (Flist, noError). Global minima value 0.0
    at four points incl. (3.0, 2.0)."""
    try:
        x = X[0]
        y = X[1]
        F = (x**2 + y - 11) ** 2 + (x + y**2 - 7) ** 2
        return [F], True
    except Exception:
        return [np.inf], False


def _no_constraints(X):
    return True


@pytest.fixture
def himmelblau_problem():
    """Standard 2-in/1-out analytic problem in AntennaCAT's optimizer calling
    convention: bounds as 1xN row arrays, targets as a list, plus the
    objective/constraint callables."""
    return {
        "lbound": np.array([[-5.0, -5.0]]),
        "ubound": np.array([[5.0, 5.0]]),
        "targets": [0.0],
        "obj_func": _himmelblau,
        "constr_func": _no_constraints,
        "known_best": 0.0,
    }


@pytest.fixture
def seeded_optimizers(monkeypatch):
    """Deterministic RNG for every vendored optimizer (see optimizer_harness)."""
    from optimizer_harness import seed_all_optimizers
    seed_all_optimizers(monkeypatch)
