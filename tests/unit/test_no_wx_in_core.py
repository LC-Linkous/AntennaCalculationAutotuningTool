##--------------------------------------------------------------------\
#   'tests/unit/test_no_wx_in_core.py'
#   Build plan Phase 5 enforcement: the non-GUI packages must not import wx.
#   Directories are added to CORE_DIRS as they are decoupled; the remaining
#   offenders are listed in STILL_COUPLED so progress is visible and a new
#   `import wx` cannot sneak into an already-clean package.
##--------------------------------------------------------------------\

import pathlib
import re

import pytest

SRC = pathlib.Path(__file__).resolve().parents[2] / "src"

# wx-free today; any `import wx` here fails CI
CORE_DIRS = ["project", "helper_func", "data_processing", "AntennaCalculator"]

# known remaining couplings (Phase 5 work); remove entries as they are fixed
STILL_COUPLED = {
    "optimizers/optimizer_integrator.py",
    "simulation_integrator/ANSYS/simIntegrator_ANSYS.py",
    "simulation_integrator/CST/simIntegrator_CST.py",
    "simulation_integrator/EMPIRE/simIntegrator_EMPIRE.py",
    "simulation_integrator/FEKO/simIntegrator_FEKO.py",
    "simulation_integrator/COMSOL/simIntegrator_COMSOL.py",
}

_IMPORT_WX = re.compile(r"^\s*(import\s+wx\b|from\s+wx\b)", re.M)


def _files(dirs):
    for d in dirs:
        yield from (SRC / d).rglob("*.py")


@pytest.mark.parametrize("path", sorted(_files(CORE_DIRS)), ids=lambda p: str(p.relative_to(SRC)))
def test_core_module_does_not_import_wx(path):
    assert not _IMPORT_WX.search(path.read_text(encoding="utf-8", errors="replace")), \
        f"{path.relative_to(SRC)} imports wx; core packages must stay GUI-free"


def test_still_coupled_list_is_current():
    """Fails when a listed file no longer imports wx (so the list shrinks), or
    when a NEW wx import appears in optimizers/ or simulation_integrator/."""
    actual = {
        str(p.relative_to(SRC)).replace("\\", "/")
        for p in _files(["optimizers", "simulation_integrator"])
        if _IMPORT_WX.search(p.read_text(encoding="utf-8", errors="replace"))
    }
    assert actual == STILL_COUPLED, (
        f"newly coupled: {sorted(actual - STILL_COUPLED)}; "
        f"now clean (remove from STILL_COUPLED): {sorted(STILL_COUPLED - actual)}"
    )
